"""Executa o GeoFusion de ponta a ponta sobre a base sintética.

O demo roda num workspace isolado (padrão: ``demo/workspace/``) que recebe uma
cópia do código (``src/``, ``dashboard/``, ``.streamlit/``, ``data/config/``) e
os dados gerados. Como todos os módulos resolvem caminhos a partir da própria
localização, o pipeline nunca lê nem escreve em ``data/`` do repositório, onde
ficam as bases operacionais locais.

Uso:
    python demo/run_demo.py                 # gera, executa e calcula métricas
    python demo/run_demo.py --skip-shadow   # somente pipeline oficial + índice
    python -m streamlit run demo/workspace/dashboard/app.py
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from demo.metrics import MetricsIntegrityError, compute  # noqa: E402
from demo.synthetic_city import DEFAULT_SEED, write_dataset  # noqa: E402

DEFAULT_WORKSPACE = REPO / "demo" / "workspace"
CODE_ITEMS = ("src", "dashboard", ".streamlit")

OFFICIAL_STAGES = [
    ("pipeline oficial", ["src/transform.py"]),
    ("índice de consulta", ["-m", "src.operational.build_lookup_index", "--root", ".", "--force"]),
]
SHADOW_STAGES = [
    ("auditoria de logradouros", ["src/transform.py", "--audit-streets"]),
    ("auditoria de geometria", ["src/transform.py", "--audit-route-geometries"]),
    ("qualidade shadow", ["src/route_geometry_audit.py", "--quality-shadow"]),
    ("validação geométrica shadow", ["src/geometry_validator.py", "--shadow"]),
    ("consenso shadow", ["src/consensus_evidence.py", "--shadow"]),
]


MARKER = ".geofusion-demo-workspace"
# Dentro do repositório, o workspace só pode ficar sob demo/workspace/.
ALLOWED_WORKSPACE_ROOT_IN_REPO = REPO / "demo" / "workspace"
# Diretórios do repositório onde o arquivo de métricas nunca pode ser gravado.
PROTECTED_OUTPUT_DIRS = tuple(REPO / name for name in ("src", "dashboard", "tests", "docs", "data", "demo", ".git", ".github", ".streamlit"))


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def validate_workspace(workspace: Path) -> Path:
    """Valida o caminho do workspace sem efeitos colaterais; devolve o caminho resolvido."""
    resolved = workspace.expanduser().resolve()
    home = Path.home().resolve()
    if resolved == Path(resolved.anchor) or resolved == home:
        raise SystemExit(f"Workspace inválido (raiz ou diretório pessoal): {resolved}")
    if _is_within(REPO, resolved):
        raise SystemExit(f"Workspace inválido (é o repositório ou um diretório ancestral dele): {resolved}")
    if _is_within(resolved, REPO) and not _is_within(resolved, ALLOWED_WORKSPACE_ROOT_IN_REPO):
        raise SystemExit(f"Workspace inválido: dentro do repositório, use {ALLOWED_WORKSPACE_ROOT_IN_REPO}")
    if resolved.exists():
        if not resolved.is_dir():
            raise SystemExit(f"Workspace inválido (não é diretório): {resolved}")
        if not (resolved / MARKER).is_file():
            raise SystemExit(f"{resolved} existe e não foi criado pelo demo; escolha outro --workspace.")
    return resolved


def validate_metrics_output(output: Path) -> Path:
    """Impede que --metrics-output sobrescreva arquivos que não sejam métricas do próprio demo."""
    if output.is_symlink():
        raise SystemExit(f"--metrics-output não pode ser um link simbólico: {output}")
    resolved = output.expanduser().resolve()
    if resolved.suffix.lower() != ".json":
        raise SystemExit(f"--metrics-output precisa terminar em .json: {resolved}")
    in_workspace_area = _is_within(resolved, ALLOWED_WORKSPACE_ROOT_IN_REPO)
    if not in_workspace_area and (resolved.parent == REPO or any(_is_within(resolved, d) for d in PROTECTED_OUTPUT_DIRS)):
        raise SystemExit(f"--metrics-output aponta para uma área protegida do repositório: {resolved}")
    if resolved.exists():
        if not resolved.is_file():
            raise SystemExit(f"--metrics-output não é um arquivo: {resolved}")
        try:
            previous = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            previous = None
        if not (isinstance(previous, dict) and previous.get("dataset") == "synthetic" and "routing" in previous):
            raise SystemExit(f"--metrics-output já existe e não é um arquivo de métricas do demo: {resolved}")
    return resolved


def prepare_workspace(workspace: Path) -> None:
    """Recria o workspace. Só apaga diretórios criados pelo próprio demo (arquivo marcador)."""
    workspace = validate_workspace(workspace)
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True)
    (workspace / MARKER).write_text("workspace descartável do demo sintético\n", encoding="utf-8")
    for item in CODE_ITEMS:
        source = REPO / item
        if source.exists():
            shutil.copytree(source, workspace / item, ignore=shutil.ignore_patterns("__pycache__"))
    (workspace / "data" / "config").mkdir(parents=True)
    shutil.copy2(REPO / "data" / "config" / "street_aliases.csv", workspace / "data" / "config" / "street_aliases.csv")


def run_stage(workspace: Path, label: str, args: list[str]) -> dict:
    started = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, "-W", "ignore", *args], cwd=workspace, capture_output=True, text=True, encoding="utf-8",
    )
    log = workspace / "demo_logs" / f"{label.replace(' ', '_')}.log"
    log.parent.mkdir(exist_ok=True)
    log.write_text(completed.stdout + "\n--- stderr ---\n" + completed.stderr, encoding="utf-8")
    return {"stage": label, "exit_code": completed.returncode, "seconds": round(time.perf_counter() - started, 2)}


def mark_synthetic(workspace: Path, manifest: dict) -> None:
    path = workspace / "data" / "processed" / "pipeline_run.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["dataset"] = "synthetic"
    payload["synthetic"] = {"generator_version": manifest["generator_version"], "seed": manifest["seed"],
                            "reference_date": manifest["reference_date"]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--recapes", type=int, default=110)
    parser.add_argument("--notifications", type=int, default=900)
    parser.add_argument("--skip-shadow", action="store_true", help="executa apenas o pipeline oficial e o índice")
    parser.add_argument("--metrics-output", type=Path, default=None, help="grava as métricas em JSON")
    args = parser.parse_args(argv)

    # Valida os dois caminhos antes de qualquer escrita ou exclusão.
    workspace = validate_workspace(args.workspace)
    output = validate_metrics_output(args.metrics_output or workspace / "demo_metrics.json")
    prepare_workspace(workspace)
    manifest = write_dataset(workspace, seed=args.seed, recapes=args.recapes, notifications=args.notifications)
    print(f"Base sintética: {manifest['counts']} (seed={manifest['seed']})")

    stages = []
    for label, stage_args in OFFICIAL_STAGES:
        result = run_stage(workspace, label, stage_args)
        stages.append(result)
        print(f"  {label}: exit={result['exit_code']} ({result['seconds']}s)")
        if result["exit_code"] != 0:
            print(f"Falha no estágio obrigatório '{label}'. Log: {workspace / 'demo_logs'}")
            return 1
        if label == "pipeline oficial":
            mark_synthetic(workspace, manifest)
    if not args.skip_shadow:
        for label, stage_args in SHADOW_STAGES:
            result = run_stage(workspace, label, stage_args)
            stages.append(result)
            print(f"  {label}: exit={result['exit_code']} ({result['seconds']}s)")

    try:
        metrics = compute(workspace)
    except MetricsIntegrityError as exc:
        print(f"Métricas não calculadas: {exc}")
        return 3
    metrics["stages"] = stages
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(metrics, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    routing, matching = metrics["routing"], metrics["matching"]
    print(f"Roteamento: {routing['expected_outcome_pct']}% com resultado esperado; "
          f"recall de geometria {routing['geometry_recall_pct']}%; geometrias indevidas {routing['false_geometry_count']}")
    print(f"Cruzamento: precisão por logradouro {matching['street_level_precision_pct']}%; "
          f"precisão por quadra {matching['block_level_precision_pct']}%")
    print(f"Métricas: {output}")
    failed = [s["stage"] for s in stages if s["exit_code"] != 0]
    if failed:
        print(f"Estágios shadow com falha: {failed}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
