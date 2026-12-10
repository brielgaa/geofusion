"""Integridade das junções e denominadores em demo/metrics.py."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from demo import metrics
from demo.metrics import MetricsIntegrityError
from demo.synthetic_city import NO_RECAPE_STREETS

LINE_WKT = "LINESTRING (323400 7351880, 323510 7351880)"


def _path_json() -> str:
    from pyproj import Transformer

    to_ll = Transformer.from_crs("EPSG:31983", "EPSG:4326", always_xy=True)
    return json.dumps([list(to_ll.transform(323400, 7351880)), list(to_ll.transform(323510, 7351880))])


def _workspace(tmp_path: Path, *, recape_truth=None, recape_out=None, notif_truth=None, notif_out=None,
               validation=None, manifest_dataset="synthetic") -> Path:
    truth_dir = tmp_path / "data" / "synthetic_truth"
    processed = tmp_path / "data" / "processed"
    truth_dir.mkdir(parents=True)
    processed.mkdir(parents=True)
    recape_truth = recape_truth if recape_truth is not None else [
        {"id": "R1", "scenario": "CLEAN", "true_street": "Rua A", "expected_status": "OK", "expects_geometry": "True", "true_wkt": LINE_WKT},
        {"id": "R2", "scenario": "UNKNOWN_STREET", "true_street": "", "expected_status": "SEM_RUA_GEOM", "expects_geometry": "False", "true_wkt": ""},
    ]
    recape_out = recape_out if recape_out is not None else [
        {"id": "R1", "status_path": "OK", "path": _path_json()},
        {"id": "R2", "status_path": "SEM_RUA_GEOM", "path": ""},
    ]
    notif_truth = notif_truth if notif_truth is not None else [
        {"numero_os": "N1", "true_street": "Rua A", "true_recape_id": "R1", "name_variant": "EXACT"},
        {"numero_os": "N2", "true_street": "Rua A", "true_recape_id": "", "name_variant": "TYPO"},
        {"numero_os": "N3", "true_street": NO_RECAPE_STREETS[0], "true_recape_id": "", "name_variant": "EXACT"},
    ]
    notif_out = notif_out if notif_out is not None else [
        {"numero_os": "N1", "metodo_match": "NOME+COORD", "id_recape": "R1"},
        {"numero_os": "N2", "metodo_match": "NOME", "id_recape": "R1"},
        {"numero_os": "N3", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
    ]
    pd.DataFrame(recape_truth).to_csv(truth_dir / "recapes_truth.csv", index=False)
    pd.DataFrame(recape_out).to_csv(processed / "recape_clean.csv", index=False)
    pd.DataFrame(notif_truth).to_csv(truth_dir / "notifications_truth.csv", index=False)
    pd.DataFrame(notif_out).to_csv(processed / "cruzamento.csv", index=False)
    if validation is not None:
        pd.DataFrame(validation).to_csv(processed / "geometry_validation_shadow.csv", index=False)
    (truth_dir / "manifest.json").write_text(json.dumps({
        "dataset": manifest_dataset, "generator_version": "test", "seed": 1, "counts": {}}), encoding="utf-8")
    (processed / "pipeline_run.json").write_text(json.dumps({"counts": {}}), encoding="utf-8")
    return tmp_path


def test_consistent_artifacts_produce_expected_metrics(tmp_path):
    result = metrics.compute(_workspace(tmp_path))
    routing, matching = result["routing"], result["matching"]
    assert routing["expected_outcome_pct"] == 100.0
    assert routing["geometry_recall_pct"] == 100.0
    assert routing["false_geometry_count"] == 0
    assert matching["matched"] == 2
    assert matching["street_level_precision_pct"] == 100.0
    assert matching["block_level_precision_pct"] == 50.0          # N2 ligado a R1, mas sua quadra não foi recapeada
    assert matching["block_level_recall_pct"] == 100.0           # denominador: só N1 tem quadra coberta
    assert matching["matched_without_block_coverage_pct"] == 50.0  # denominador: N2 e N3
    assert matching["correctly_unmatched_on_streets_without_recape_pct"] == 100.0


def test_missing_notification_in_output_fails_instead_of_counting_as_linked(tmp_path):
    # Antes, a junção left gerava NaN em metodo_match/id_recape e o registro contava como vinculado.
    workspace = _workspace(tmp_path, notif_out=[
        {"numero_os": "N1", "metodo_match": "NOME+COORD", "id_recape": "R1"},
        {"numero_os": "N2", "metodo_match": "NOME", "id_recape": "R1"},
    ])
    with pytest.raises(MetricsIntegrityError, match="ausentes na saída"):
        metrics.matching_metrics(workspace)


def test_missing_recape_in_output_fails(tmp_path):
    workspace = _workspace(tmp_path, recape_out=[{"id": "R1", "status_path": "OK", "path": _path_json()}])
    with pytest.raises(MetricsIntegrityError, match="ausentes na saída"):
        metrics.routing_metrics(workspace)


def test_extra_record_in_output_fails(tmp_path):
    workspace = _workspace(tmp_path, notif_out=[
        {"numero_os": "N1", "metodo_match": "NOME+COORD", "id_recape": "R1"},
        {"numero_os": "N2", "metodo_match": "NOME", "id_recape": "R1"},
        {"numero_os": "N3", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
        {"numero_os": "N9", "metodo_match": "NOME", "id_recape": "R1"},
    ])
    with pytest.raises(MetricsIntegrityError, match="sem gabarito"):
        metrics.matching_metrics(workspace)


@pytest.mark.parametrize("side", ["truth", "output"])
def test_duplicated_identifiers_fail(tmp_path, side):
    duplicated = [{"id": "R1", "status_path": "OK", "path": _path_json()}] * 2 + [{"id": "R2", "status_path": "SEM_RUA_GEOM", "path": ""}]
    kwargs = {"recape_out": duplicated} if side == "output" else {"recape_truth": [
        {"id": "R1", "scenario": "CLEAN", "true_street": "Rua A", "expected_status": "OK", "expects_geometry": "True", "true_wkt": LINE_WKT}] * 2}
    with pytest.raises(MetricsIntegrityError, match="duplicado"):
        metrics.routing_metrics(_workspace(tmp_path, **kwargs))


def test_empty_identifier_fails(tmp_path):
    workspace = _workspace(tmp_path, notif_out=[
        {"numero_os": "N1", "metodo_match": "NOME+COORD", "id_recape": "R1"},
        {"numero_os": "N2", "metodo_match": "NOME", "id_recape": "R1"},
        {"numero_os": "", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
    ])
    with pytest.raises(MetricsIntegrityError, match="sem 'numero_os'"):
        metrics.matching_metrics(workspace)


def test_empty_match_fields_are_not_treated_as_linked(tmp_path):
    workspace = _workspace(tmp_path, notif_out=[
        {"numero_os": "N1", "metodo_match": "NOME+COORD", "id_recape": "R1"},
        {"numero_os": "N2", "metodo_match": "", "id_recape": ""},
        {"numero_os": "N3", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
    ])
    with pytest.raises(MetricsIntegrityError, match="sem metodo_match"):
        metrics.matching_metrics(workspace)


@pytest.mark.parametrize("method,linked", [("NOME", ""), ("SEM_COBERTURA", "R1")])
def test_incoherent_match_signals_fail(tmp_path, method, linked):
    workspace = _workspace(tmp_path, notif_out=[
        {"numero_os": "N1", "metodo_match": "NOME+COORD", "id_recape": "R1"},
        {"numero_os": "N2", "metodo_match": method, "id_recape": linked},
        {"numero_os": "N3", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
    ])
    with pytest.raises(MetricsIntegrityError, match="incoerentes"):
        metrics.matching_metrics(workspace)


def test_link_to_unknown_recape_fails(tmp_path):
    workspace = _workspace(tmp_path, notif_out=[
        {"numero_os": "N1", "metodo_match": "NOME+COORD", "id_recape": "R404"},
        {"numero_os": "N2", "metodo_match": "NOME", "id_recape": "R1"},
        {"numero_os": "N3", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
    ])
    with pytest.raises(MetricsIntegrityError, match="id_recape sem gabarito"):
        metrics.matching_metrics(workspace)


def test_zero_denominators_yield_undefined_metrics(tmp_path):
    workspace = _workspace(tmp_path, notif_out=[
        {"numero_os": "N1", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
        {"numero_os": "N2", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
        {"numero_os": "N3", "metodo_match": "SEM_COBERTURA", "id_recape": ""},
    ])
    result = metrics.matching_metrics(workspace)
    assert result["matched"] == 0
    assert result["street_level_precision_pct"] is None
    assert result["block_level_precision_pct"] is None
    assert result["block_level_recall_pct"] == 0.0


def test_invalid_truth_flag_fails(tmp_path):
    workspace = _workspace(tmp_path, recape_truth=[
        {"id": "R1", "scenario": "CLEAN", "true_street": "Rua A", "expected_status": "OK", "expects_geometry": "", "true_wkt": LINE_WKT},
        {"id": "R2", "scenario": "UNKNOWN_STREET", "true_street": "", "expected_status": "SEM_RUA_GEOM", "expects_geometry": "False", "true_wkt": ""},
    ])
    with pytest.raises(MetricsIntegrityError, match="valores inválidos"):
        metrics.routing_metrics(workspace)


def test_invalid_path_fails(tmp_path):
    workspace = _workspace(tmp_path, recape_out=[
        {"id": "R1", "status_path": "OK", "path": "[[1, 2]"},
        {"id": "R2", "status_path": "SEM_RUA_GEOM", "path": ""},
    ])
    with pytest.raises(MetricsIntegrityError, match="path inválido"):
        metrics.routing_metrics(workspace)


def test_missing_status_fails(tmp_path):
    workspace = _workspace(tmp_path, recape_out=[
        {"id": "R1", "status_path": "", "path": _path_json()},
        {"id": "R2", "status_path": "SEM_RUA_GEOM", "path": ""},
    ])
    with pytest.raises(MetricsIntegrityError, match="sem status_path"):
        metrics.routing_metrics(workspace)


def test_shadow_validation_with_unknown_or_duplicated_ids_fails(tmp_path):
    workspace = _workspace(tmp_path, validation=[{"id": "R9", "validation_class": "REJECTED"}])
    with pytest.raises(MetricsIntegrityError, match="ids sem gabarito"):
        metrics.shadow_metrics(workspace)
    duplicated = _workspace(tmp_path / "dup", validation=[{"id": "R2", "validation_class": "REJECTED"}] * 2)
    with pytest.raises(MetricsIntegrityError, match="duplicado"):
        metrics.shadow_metrics(duplicated)


def test_shadow_rejection_rate_uses_only_records_without_valid_geometry(tmp_path):
    workspace = _workspace(tmp_path, validation=[
        {"id": "R1", "validation_class": "REJECTED"},   # tinha geometria válida: fora do denominador
        {"id": "R2", "validation_class": "REJECTED"},
    ])
    result = metrics.shadow_metrics(workspace)
    assert result["shadow_estimates_evaluated"] == 2
    assert result["shadow_estimates_without_valid_geometry"] == 1
    assert result["shadow_correct_rejection_pct"] == 100.0


def test_missing_output_file_and_non_synthetic_manifest_fail(tmp_path):
    workspace = _workspace(tmp_path)
    (workspace / "data" / "processed" / "cruzamento.csv").unlink()
    with pytest.raises(MetricsIntegrityError, match="Arquivo ausente"):
        metrics.matching_metrics(workspace)
    with pytest.raises(MetricsIntegrityError, match="dataset=synthetic"):
        metrics.compute(_workspace(tmp_path / "real", manifest_dataset="operational"))
