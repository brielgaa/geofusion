"""Métricas do demo calculadas exclusivamente sobre a base sintética.

Compara os artefatos gerados pelo pipeline com o gabarito produzido pelo
gerador. Nenhum número aqui vem de dados operacionais.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from shapely import wkt
from shapely.geometry import LineString
from pyproj import Transformer

TO_METRIC = Transformer.from_crs("EPSG:4326", "EPSG:31983", always_xy=True)


def _path_to_metric(path_json: str) -> LineString | None:
    try:
        coords = json.loads(path_json)
    except (TypeError, ValueError):
        return None
    if not isinstance(coords, list) or len(coords) < 2:
        return None
    return LineString([TO_METRIC.transform(lon, lat) for lon, lat in coords])


def _pct(numerator: float, denominator: float) -> float | None:
    return round(100.0 * numerator / denominator, 1) if denominator else None


def routing_metrics(workspace: Path) -> dict:
    truth = pd.read_csv(workspace / "data" / "synthetic_truth" / "recapes_truth.csv", dtype=str, keep_default_na=False)
    output = pd.read_csv(workspace / "data" / "processed" / "recape_clean.csv", dtype=str, keep_default_na=False)
    frame = truth.merge(output[["id", "status_path", "path", "comprimento_path_m", "resolucao_via"]], on="id", how="left")

    frame["status_ok"] = [status in expected.split("|") for status, expected in zip(frame["status_path"], frame["expected_status"])]
    frame["has_geometry"] = frame["path"].str.len() > 0
    expects = frame["expects_geometry"].eq("True")

    overlap, hausdorff = [], []
    for _, row in frame[expects & frame["has_geometry"]].iterrows():
        produced = _path_to_metric(row["path"])
        expected = wkt.loads(row["true_wkt"]) if row["true_wkt"] else None
        if produced is None or expected is None:
            continue
        covered = produced.buffer(3.0).intersection(expected).length / expected.length if expected.length else 0.0
        overlap.append(covered)
        hausdorff.append(produced.hausdorff_distance(expected))

    per_scenario = (
        frame.groupby("scenario")
        .agg(records=("id", "count"), expected_outcome=("status_ok", "sum"), with_geometry=("has_geometry", "sum"))
        .reset_index()
    )
    per_scenario["expected_outcome_pct"] = [
        _pct(ok, total) for ok, total in zip(per_scenario["expected_outcome"], per_scenario["records"])
    ]
    false_geometry = int((~expects & frame["has_geometry"]).sum())
    return {
        "records": int(len(frame)),
        "expected_outcome_pct": _pct(int(frame["status_ok"].sum()), len(frame)),
        "geometry_recall_pct": _pct(int((expects & frame["has_geometry"]).sum()), int(expects.sum())),
        "false_geometry_count": false_geometry,
        "geometry_overlap_median_pct": round(100 * pd.Series(overlap).median(), 1) if overlap else None,
        "geometry_overlap_p10_pct": round(100 * pd.Series(overlap).quantile(0.10), 1) if overlap else None,
        "hausdorff_median_m": round(float(pd.Series(hausdorff).median()), 2) if hausdorff else None,
        "hausdorff_max_m": round(float(pd.Series(hausdorff).max()), 2) if hausdorff else None,
        "status_distribution": frame["status_path"].value_counts().sort_index().to_dict(),
        "per_scenario": per_scenario.to_dict("records"),
    }


def matching_metrics(workspace: Path) -> dict:
    truth = pd.read_csv(workspace / "data" / "synthetic_truth" / "notifications_truth.csv", dtype=str, keep_default_na=False)
    recape_truth = pd.read_csv(workspace / "data" / "synthetic_truth" / "recapes_truth.csv", dtype=str, keep_default_na=False)
    output = pd.read_csv(workspace / "data" / "processed" / "cruzamento.csv", dtype=str, keep_default_na=False)
    frame = truth.merge(output[["numero_os", "metodo_match", "id_recape"]], on="numero_os", how="left")
    street_of = dict(zip(recape_truth["id"], recape_truth["true_street"]))
    frame["matched"] = frame["metodo_match"].ne("SEM_COBERTURA") & frame["id_recape"].ne("")
    frame["matched_street"] = frame["id_recape"].map(street_of).fillna("")
    frame["truly_covered"] = frame["true_recape_id"].ne("")
    frame["exact_link"] = frame["matched"] & frame["id_recape"].eq(frame["true_recape_id"])
    frame["street_link"] = frame["matched"] & frame["matched_street"].eq(frame["true_street"])

    from demo.synthetic_city import NO_RECAPE_STREETS
    on_street_without_recape = frame["true_street"].isin(NO_RECAPE_STREETS)
    matched = frame[frame["matched"]]
    covered = frame[frame["truly_covered"]]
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
        "matched_pct": _pct(len(matched), len(frame)),
        "street_level_precision_pct": _pct(int(matched["street_link"].sum()), len(matched)),
        "block_level_precision_pct": _pct(int(matched["exact_link"].sum()), len(matched)),
        "block_level_recall_pct": _pct(int(covered["exact_link"].sum()), len(covered)),
        "matched_without_block_coverage_pct": _pct(int((frame["matched"] & ~frame["truly_covered"]).sum()), int((~frame["truly_covered"]).sum())),
        "notifications_on_streets_without_recape": int(on_street_without_recape.sum()),
        "correctly_unmatched_on_streets_without_recape_pct": _pct(
            int((on_street_without_recape & ~frame["matched"]).sum()), int(on_street_without_recape.sum())),
        "by_method": by_method.to_dict("records"),
        "by_name_variant": by_variant.to_dict("records"),
    }


def shadow_metrics(workspace: Path) -> dict:
    processed = workspace / "data" / "processed"
    result = {}
    for name in ("street_resolution_report.json", "route_geometry_quality_report.json",
                 "geometry_validation_report.json", "consensus_evidence_report.json"):
        path = processed / name
        result[name] = path.exists()
    for name, column in (("route_geometry_quality_shadow.csv", "geometry_confidence"),
                         ("geometry_validation_shadow.csv", "validation_class"),
                         ("consensus_evidence_shadow.csv", "consensus_class")):
        path = processed / name
        if path.exists():
            frame = pd.read_csv(path, dtype=str, keep_default_na=False)
            if column in frame.columns:
                result[f"{name}:{column}"] = frame[column].value_counts().sort_index().to_dict()
    truth_path = workspace / "data" / "synthetic_truth" / "recapes_truth.csv"
    validation_path = processed / "geometry_validation_shadow.csv"
    if truth_path.exists() and validation_path.exists():
        truth = pd.read_csv(truth_path, dtype=str, keep_default_na=False)
        validation = pd.read_csv(validation_path, dtype=str, keep_default_na=False)
        joined = validation.merge(truth[["id", "expects_geometry", "scenario"]], on="id", how="left")
        # Sem geometria correta possível, uma estimativa só pode ser rejeitada.
        no_valid_geometry = joined["expects_geometry"].eq("False")
        correctly_rejected = no_valid_geometry & joined["validation_class"].eq("REJECTED")
        result["shadow_estimates_evaluated"] = int(len(joined))
        result["shadow_estimates_without_valid_geometry"] = int(no_valid_geometry.sum())
        result["shadow_correct_rejection_pct"] = _pct(int(correctly_rejected.sum()), int(no_valid_geometry.sum()))
        result["shadow_estimates_by_scenario"] = joined["scenario"].value_counts().sort_index().to_dict()
    return result


def compute(workspace: Path) -> dict:
    manifest = json.loads((workspace / "data" / "synthetic_truth" / "manifest.json").read_text(encoding="utf-8"))
    run = json.loads((workspace / "data" / "processed" / "pipeline_run.json").read_text(encoding="utf-8"))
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
