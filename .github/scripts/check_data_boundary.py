"""Falha se arquivos de dados operacionais ou artefatos gerados forem versionados.

Regras estruturais (não dependem de listas de termos):
- nada versionado em data/raw, data/processed, data/cache ou demo/workspace;
- planilhas, bancos, PDFs e formatos geoespaciais não são versionados;
- CSV só em data/config/ e tests/;
- imagens só em docs/img/.
"""
from __future__ import annotations

import subprocess
import sys

FORBIDDEN_PREFIXES = ("data/raw/", "data/processed/", "data/cache/", "data/synthetic_truth/", "demo/workspace/")
FORBIDDEN_SUFFIXES = (".xlsx", ".xls", ".xlsm", ".sqlite", ".sqlite3", ".db", ".pdf", ".geojson", ".shp", ".dbf",
                      ".gpkg", ".parquet", ".pkl", ".pickle", ".kml", ".kmz", ".zip")
CSV_ALLOWED = ("data/config/", "tests/")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
IMAGE_ALLOWED = ("docs/img/",)


def main() -> int:
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    problems = []
    for path in files:
        lower = path.lower()
        if lower.startswith(FORBIDDEN_PREFIXES):
            problems.append(f"{path}: diretório de dados locais")
        elif lower.endswith(FORBIDDEN_SUFFIXES):
            problems.append(f"{path}: formato de dados não versionável")
        elif lower.endswith(".csv") and not lower.startswith(CSV_ALLOWED):
            problems.append(f"{path}: CSV fora de data/config/ ou tests/")
        elif lower.endswith(IMAGE_SUFFIXES) and not lower.startswith(IMAGE_ALLOWED):
            problems.append(f"{path}: imagem fora de docs/img/")
    for problem in problems:
        print(f"::error::{problem}")
    print(f"{len(files)} arquivos verificados, {len(problems)} problema(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
