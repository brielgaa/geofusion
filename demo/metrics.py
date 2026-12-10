"""Métricas do demo calculadas exclusivamente sobre a base sintética.

Compara os artefatos gerados pelo pipeline com o gabarito produzido pelo
gerador. Nenhum número aqui vem de dados operacionais.

Antes de calcular qualquer métrica, as junções entre gabarito e saídas do
pipeline são validadas: identificadores vazios, duplicados, ausentes ou
desconhecidos interrompem o cálculo com ``MetricsIntegrityError``. Uma métrica
calculada sobre uma junção incompleta seria enganosa, então o demo falha em vez
de publicá-la.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from pyproj import Transformer
from shapely import wkt
from shapely.geometry import LineString

TO_METRIC = Transformer.from_crs("EPSG:4326", "EPSG:31983", always_xy=True)
NO_MATCH = "SEM_COBERTURA"
SAMPLE = 5


class MetricsIntegrityError(RuntimeError):
    """Os artefatos não permitem calcular métricas confiáveis."""


def _read(path: Path, required: tuple[str, ...]) -> pd.DataFrame:
    if not path.exists():
        raise MetricsIntegrityError(f"Arquivo ausente: {path}")
    # dtype=str + keep_default_na=False: célula vazia vira "", nunca NaN.
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise MetricsIntegrityError(f"{path.name}: colunas ausentes {missing}")
    return frame


def _sample(values) -> list[str]:
    return sorted(str(value) for value in values)[:SAMPLE]


def _require_unique_ids(frame: pd.DataFrame, column: str, name: str) -> None:
    ids = frame[column].str.strip()
    if ids.eq("").any():
        raise MetricsIntegrityError(f"{name}: {int(ids.eq('').sum())} registro(s) sem '{column}'")
    duplicated = ids[ids.duplicated(keep=False)]
    if not duplicated.empty:
        raise MetricsIntegrityError(
            f"{name}: {duplicated.nunique()} '{column}' duplicado(s), ex.: {_sample(duplicated.unique())}")


def _join_one_to_one(truth: pd.DataFrame, output: pd.DataFrame, column: str, name: str) -> pd.DataFrame:
    """Junção 1:1 exigindo o mesmo conjunto de identificadores dos dois lados."""
    _require_unique_ids(truth, column, f"gabarito de {name}")
    _require_unique_ids(output, column, f"saída de {name}")
    missing = set(truth[column]) - set(output[column])
    extra = set(output[column]) - set(truth[column])
    if missing:
        raise MetricsIntegrityError(f"{name}: {len(missing)} registro(s) do gabarito ausentes na saída, ex.: {_sample(missing)}")
    if extra:
        raise MetricsIntegrityError(f"{name}: {len(extra)} registro(s) na saída sem gabarito, ex.: {_sample(extra)}")
    joined = truth.merge(output, on=column, how="inner", validate="one_to_one", suffixes=("", "_output"))
    if len(joined) != len(truth):  # salvaguarda; não deve ocorrer após as verificações acima
        raise MetricsIntegrityError(f"{name}: junção produziu {len(joined)} linhas para {len(truth)} registros")
    return joined


def _bool_column(series: pd.Series, name: str) -> pd.Series:
    invalid = sorted(set(series) - {"True", "False"})
    if invalid:
        raise MetricsIntegrityError(f"{name}: valores inválidos {invalid[:SAMPLE]}")
    return series.eq("True")


def _path_to_metric(path_json: str) -> LineString:
    """Converte o ``path`` [[lon, lat], ...] da saída para metros; erro se for inválido."""
    try:
        coords = json.loads(path_json)
        if not isinstance(coords, list) or len(coords) < 2:
            raise ValueError("menos de dois vértices")
        return LineString([TO_METRIC.transform(float(lon), float(lat)) for lon, lat in coords])
    except (TypeError, ValueError) as exc:
        raise MetricsIntegrityError(f"path inválido: {exc}") from exc


def _pct(numerator: float, denominator: float) -> float | None:
    """Percentual com uma casa; ``None`` quando o denominador é zero (métrica indefinida)."""
    return round(100.0 * numerator / denominator, 1) if denominator else None


def routing_metrics(workspace: Path) -> dict:
    truth = _read(workspace / "data" / "synthetic_truth" / "recapes_truth.csv",
                  ("id", "scenario", "expected_status", "expects_geometry", "true_wkt"))
    output = _read(workspace / "data" / "processed" / "recape_clean.csv", ("id", "status_path", "path"))
    frame = _join_one_to_one(truth, output[["id", "status_path", "path"]], "id", "recapes")

    empty_status = frame["status_path"].str.strip().eq("")
    if empty_status.any():
        raise MetricsIntegrityError(f"recapes: {int(empty_status.sum())} registro(s) sem status_path")
    expects = _bool_column(frame["expects_geometry"], "recapes_truth.expects_geometry")
    if (expects & frame["true_wkt"].str.strip().eq("")).any():
        raise MetricsIntegrityError("recapes_truth: registro que espera geometria sem true_wkt")
    frame["status_ok"] = [status in expected.split("|") for status, expected in zip(frame["status_path"], frame["expected_status"])]
    frame["has_geometry"] = frame["path"].str.strip().ne("")

    overlap, hausdorff = [], []
    for _, row in frame[expects & frame["has_geometry"]].iterrows():
        produced = _path_to_metric(row["path"])
        expected = wkt.loads(row["true_wkt"])
        overlap.append(produced.buffer(3.0).intersection(expected).length / expected.length if expected.length else 0.0)
        hausdorff.append(produced.hausdorff_distance(expected))

    per_scenario = (
        frame.groupby("scenario")
        .agg(records=("id", "count"), expected_outcome=("status_ok", "sum"), with_geometry=("has_geometry", "sum"))
        .reset_index()
    )
    per_scenario["expected_outcome_pct"] = [
        _pct(ok, total) for ok, total in zip(per_scenario["expected_outcome"], per_scenario["records"])
    ]
    with_valid_geometry = int(expects.sum())
    return {
        "records": int(len(frame)),
        "records_expecting_geometry": with_valid_geometry,
        "expected_outcome_pct": _pct(int(frame["status_ok"].sum()), len(frame)),
        "geometry_recall_pct": _pct(int((expects & frame["has_geometry"]).sum()), with_valid_geometry),
        "false_geometry_count": int((~expects & frame["has_geometry"]).sum()),
        "geometry_overlap_median_pct": round(100 * pd.Series(overlap).median(), 1) if overlap else None,
        "geometry_overlap_p10_pct": round(100 * pd.Series(overlap).quantile(0.10), 1) if overlap else None,
        "hausdorff_median_m": round(float(pd.Series(hausdorff).median()), 2) if hausdorff else None,
        "hausdorff_max_m": round(float(pd.Series(hausdorff).max()), 2) if hausdorff else None,
        "status_distribution": frame["status_path"].value_counts().sort_index().to_dict(),
        "per_scenario": per_scenario.to_dict("records"),
    }


def matching_metrics(workspace: Path) -> dict:
    from demo.synthetic_city import NO_RECAPE_STREETS

    truth = _read(workspace / "data" / "synthetic_truth" / "notifications_truth.csv",
                  ("numero_os", "true_street", "true_recape_id", "name_variant"))
    recape_truth = _read(workspace / "data" / "synthetic_truth" / "recapes_truth.csv", ("id", "true_street"))
    _require_unique_ids(recape_truth, "id", "gabarito de recapes")
    output = _read(workspace / "data" / "processed" / "cruzamento.csv", ("numero_os", "metodo_match", "id_recape"))
    frame = _join_one_to_one(truth, output[["numero_os", "metodo_match", "id_recape"]], "numero_os", "notificações")

    method = frame["metodo_match"].str.strip()
    linked_id = frame["id_recape"].str.strip()
    if method.eq("").any():
        raise MetricsIntegrityError(f"notificações: {int(method.eq('').sum())} registro(s) sem metodo_match")
    # Vínculo exige método diferente de SEM_COBERTURA e id_recape preenchido; os dois sinais precisam concordar.
    inconsistent = method.ne(NO_MATCH) != linked_id.ne("")
    if inconsistent.any():
        raise MetricsIntegrityError(
            f"notificações: {int(inconsistent.sum())} registro(s) com metodo_match e id_recape incoerentes, "
            f"ex.: {_sample(frame.loc[inconsistent, 'numero_os'])}")
    frame["matched"] = method.ne(NO_MATCH)
    unknown = set(linked_id[frame["matched"]]) - set(recape_truth["id"])
    if unknown:
        raise MetricsIntegrityError(f"notificações: id_recape sem gabarito, ex.: {_sample(unknown)}")

    street_of = dict(zip(recape_truth["id"], recape_truth["true_street"]))
    frame["matched_street"] = linked_id.map(street_of).where(frame["matched"], "")
    frame["truly_covered"] = frame["true_recape_id"].str.strip().ne("")
    frame["exact_link"] = frame["matched"] & linked_id.eq(frame["true_recape_id"].str.strip())
    frame["street_link"] = frame["matched"] & frame["matched_street"].eq(frame["true_street"])
    on_street_without_recape = frame["true_street"].isin(NO_RECAPE_STREETS)

    matched = frame[frame["matched"]]
    covered = frame[frame["truly_covered"]]
    not_covered = frame[~frame["truly_covered"]]
    by_method = (
        matched.groupby("metodo_match")
        .agg(matches=("numero_os", "count"), street_correct=("street_link", "sum"), block_correct=("exact_link", "sum"))
        .reset_index()
    )
    by_method["street_precision_pct"] = [_pct(a, b) for a, b in zip(by_method["street_correct"], by_method["matches"])]
    by_method["block_precision_pct"] = [_pct(a, b) for a, b in zip(by_method["block_correct"], by_method["matches"])]
    # Recall por variante de grafia: só faz sentido onde a via tem ao menos um recape.
    linkable = frame[~on_street_without_recape]
    by_variant = (
        linkable.groupby("name_variant")
        .agg(notifications=("numero_os", "count"), linked_to_true_street=("street_link", "sum"))
        .reset_index()
    )
    by_variant["street_recall_pct"] = [_pct(a, b) for a, b in zip(by_variant["linked_to_true_street"], by_variant["notifications"])]
    return {
        "notifications": int(len(frame)),
        "matched": int(len(matched)),
        "matched_pct": _pct(len(matched), len(frame)),
        "street_level_precision_pct": _pct(int(matched["street_link"].sum()), len(matched)),
        "block_level_precision_pct": _pct(int(matched["exact_link"].sum()), len(matched)),
        "block_level_recall_pct": _pct(int(covered["exact_link"].sum()), len(covered)),
        "matched_without_block_coverage_pct": _pct(int(not_covered["matched"].sum()), len(not_covered)),
        "notifications_on_streets_without_recape": int(on_street_without_recape.sum()),
        "correctly_unmatched_on_streets_without_recape_pct": _pct(
            int((on_street_without_recape & ~frame["matched"]).sum()), int(on_street_without_recape.sum())),
        "by_method": by_method.to_dict("records"),
        "by_name_variant": by_variant.to_dict("records"),
    }


def shadow_metrics(workspace: Path) -> dict:
    processed = workspace / "data" / "processed"
    result: dict = {}
    for name in ("street_resolution_report.json", "route_geometry_quality_report.json",
                 "geometry_validation_report.json", "consensus_evidence_report.json"):
        result[name] = (processed / name).exists()
    for name, column in (("route_geometry_quality_shadow.csv", "geometry_confidence"),
                         ("geometry_validation_shadow.csv", "validation_class"),
                         ("consensus_evidence_shadow.csv", "consensus_class")):
        path = processed / name
        if path.exists():
            frame = pd.read_csv(path, dtype=str, keep_default_na=False)
            if column in frame.columns:
                result[f"{name}:{column}"] = frame[column].value_counts().sort_index().to_dict()

    validation_path = processed / "geometry_validation_shadow.csv"
    if validation_path.exists():
        truth = _read(workspace / "data" / "synthetic_truth" / "recapes_truth.csv", ("id", "expects_geometry", "scenario"))
        _require_unique_ids(truth, "id", "gabarito de recapes")
        validation = _read(validation_path, ("id", "validation_class"))
        _require_unique_ids(validation, "id", "validação shadow")
        unknown = set(validation["id"]) - set(truth["id"])
        if unknown:
            raise MetricsIntegrityError(f"validação shadow: ids sem gabarito, ex.: {_sample(unknown)}")
        joined = validation[["id", "validation_class"]].merge(
            truth[["id", "expects_geometry", "scenario"]], on="id", how="inner", validate="one_to_one")
        # Sem geometria correta possível, uma estimativa só pode ser rejeitada.
        no_valid_geometry = ~_bool_column(joined["expects_geometry"], "recapes_truth.expects_geometry")
        correctly_rejected = no_valid_geometry & joined["validation_class"].eq("REJECTED")
        result["shadow_estimates_evaluated"] = int(len(joined))
        result["shadow_estimates_without_valid_geometry"] = int(no_valid_geometry.sum())
        result["shadow_correct_rejection_pct"] = _pct(int(correctly_rejected.sum()), int(no_valid_geometry.sum()))
        result["shadow_estimates_by_scenario"] = joined["scenario"].value_counts().sort_index().to_dict()
    return result


def compute(workspace: Path) -> dict:
    manifest_path = workspace / "data" / "synthetic_truth" / "manifest.json"
    run_path = workspace / "data" / "processed" / "pipeline_run.json"
    for path in (manifest_path, run_path):
        if not path.exists():
            raise MetricsIntegrityError(f"Arquivo ausente: {path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("dataset") != "synthetic":
        raise MetricsIntegrityError("manifest.json não declara dataset=synthetic; métricas recusadas")
    run = json.loads(run_path.read_text(encoding="utf-8"))
    return {
        "dataset": "synthetic",
        "generator_version": manifest["generator_version"],
        "seed": manifest["seed"],
        "inputs": manifest["counts"],
        "routing": routing_metrics(workspace),
        "matching": matching_metrics(workspace),
        "shadow_layers": shadow_metrics(workspace),
        "pipeline_counts": run.get("counts", {}),
    }
