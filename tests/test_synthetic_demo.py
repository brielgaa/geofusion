"""Testes da base sintética e do demo de ponta a ponta."""
from __future__ import annotations

import json
import re

import pandas as pd
import pytest

import transform
from demo import run_demo
from demo.synthetic_city import CRS_METRIC, DEFAULT_SEED, REFERENCE_DATE, write_dataset


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    workspace = tmp_path_factory.mktemp("synthetic")
    manifest = write_dataset(workspace)
    return workspace, manifest


def test_generation_is_deterministic(tmp_path, dataset):
    _, manifest = dataset
    other = write_dataset(tmp_path)
    assert other["content_sha256"] == manifest["content_sha256"]
    assert other["counts"] == manifest["counts"]


def test_different_seed_changes_content(tmp_path, dataset):
    _, manifest = dataset
    other = write_dataset(tmp_path, seed=DEFAULT_SEED + 1)
    assert other["content_sha256"] != manifest["content_sha256"]


def test_manifest_declares_synthetic_dataset(dataset):
    _, manifest = dataset
    assert manifest["dataset"] == "synthetic"
    assert manifest["reference_date"] == REFERENCE_DATE.isoformat()
    assert manifest["counts"]["recapes"] >= 100
    assert manifest["counts"]["notifications"] == 900
    assert set(manifest["scenarios"]) >= {"CLEAN", "TYPO", "GAP", "UNKNOWN_STREET", "NON_CROSSING", "FULL_EXTENT"}


def test_network_follows_segment_schema(dataset):
    workspace, _ = dataset
    payload = json.loads((workspace / "data" / "cache" / "geosampa_segmento_logradouro.geojson").read_text(encoding="utf-8"))
    assert payload["crs"]["properties"]["name"] == CRS_METRIC
    required = {"codlog", "nm_logradouro", "cd_numero_ordem_segmento", "cd_numero_inicial_par",
                "cd_numero_final_par", "cd_numero_inicial_impar", "cd_numero_final_impar", "cd_identificador"}
    for feature in payload["features"]:
        assert required <= set(feature["properties"])
        assert feature["geometry"]["type"] == "LineString"
        assert feature["properties"]["tx_fonte"] == "SINTETICO"


def test_generated_files_are_read_by_official_loaders(dataset, monkeypatch):
    workspace, manifest = dataset
    monkeypatch.setattr(transform, "RAW_DIR", str(workspace / "data" / "raw"))
    recape = transform.load_recape()
    convias = transform.load_sgz_convias()
    sgz156 = transform.load_sgz_156()
    assert len(recape) == manifest["counts"]["recapes"]
    assert len(convias) == manifest["counts"]["notifications_convias"]
    assert len(sgz156) == manifest["counts"]["notifications_156"]
    # As coordenadas (inclusive o formato legado do Convias) caem nos limites aceitos pelo pipeline.
    for frame in (recape, convias, sgz156):
        valid = frame.dropna(subset=["latitude", "longitude"])
        assert len(valid) > 0
        assert all(transform.coordenada_valida(lat, lon) for lat, lon in zip(valid["latitude"], valid["longitude"]))
    assert sgz156["data_recebimento"].notna().all()


def test_no_real_identifiers_in_generated_inputs(dataset):
    workspace, _ = dataset
    raw = workspace / "data" / "raw"
    text = (raw / "sgz_convias.csv").read_text(encoding="utf-8") + (raw / "sgz_156.csv").read_text(encoding="utf-8")
    ceps = re.findall(r"\|(\d{5}-\d{3})\|", text)
    assert ceps and all(cep.startswith("00") for cep in ceps)
    assert "@" not in text
    recape = pd.read_excel(raw / "recape.xlsx", dtype=str)
    assert recape["id"].str.startswith("DEMO-").all()


def test_workspace_guard_refuses_repository_data(tmp_path):
    with pytest.raises(SystemExit):
        run_demo.prepare_workspace(run_demo.REPO / "data" / "processed")
    unmarked = tmp_path / "existing"
    unmarked.mkdir()
    (unmarked / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        run_demo.prepare_workspace(unmarked)
    assert (unmarked / "keep.txt").exists()


@pytest.mark.demo
def test_end_to_end_demo_on_synthetic_data(tmp_path):
    workspace = tmp_path / "workspace"
    metrics_path = tmp_path / "metrics.json"
    assert run_demo.main(["--workspace", str(workspace), "--metrics-output", str(metrics_path)]) == 0
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    run = json.loads((workspace / "data" / "processed" / "pipeline_run.json").read_text(encoding="utf-8"))
    assert run["dataset"] == "synthetic"
    routing, matching, shadow = metrics["routing"], metrics["matching"], metrics["shadow_layers"]
    assert routing["false_geometry_count"] == 0
    assert routing["expected_outcome_pct"] >= 95.0
    assert routing["geometry_recall_pct"] >= 95.0
    assert routing["hausdorff_median_m"] <= 1.0
    assert matching["street_level_precision_pct"] >= 98.0
    assert shadow["shadow_correct_rejection_pct"] == 100.0
    # O repositório real nunca é tocado pelo demo.
    assert not (run_demo.REPO / "data" / "synthetic_truth").exists()
