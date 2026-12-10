"""Figura estática da cidade sintética (malha, recapes roteados e notificações)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from pyproj import Transformer
from shapely.geometry import shape

TO_METRIC = Transformer.from_crs("EPSG:4326", "EPSG:31983", always_xy=True)


def render(workspace: Path, output: Path) -> None:
    network = json.loads((workspace / "data" / "cache" / "geosampa_segmento_logradouro.geojson").read_text(encoding="utf-8"))
    recapes = pd.read_csv(workspace / "data" / "processed" / "recape_clean.csv", dtype=str, keep_default_na=False)
    notifications = pd.read_csv(workspace / "data" / "processed" / "cruzamento.csv", dtype=str, keep_default_na=False)
    fig, ax = plt.subplots(figsize=(10, 9), dpi=110)
    fig.patch.set_facecolor("#0B1220"); ax.set_facecolor("#0B1220")
    for feature in network["features"]:
        x, y = shape(feature["geometry"]).xy
        ax.plot(x, y, color="#2B3A52", linewidth=1.2, zorder=1)
    colors = {"CONCLUIDO": "#3FB950", "EM EXECUCAO": "#D29922", "PLANEJADO": "#58A6FF"}
    for _, row in recapes[recapes["path"] != ""].iterrows():
        coords = [TO_METRIC.transform(lon, lat) for lon, lat in json.loads(row["path"])]
        xs, ys = zip(*coords)
        ax.plot(xs, ys, color=colors.get(row["status"], "#8B949E"), linewidth=3.2, solid_capstyle="round", zorder=2)
    points = notifications[(notifications["longitude"] != "") & (notifications["latitude"] != "")]
    xy = [TO_METRIC.transform(float(lon), float(lat)) for lon, lat in zip(points["longitude"], points["latitude"])]
    ax.scatter([p[0] for p in xy], [p[1] for p in xy], s=5, color="#F0F6FC", alpha=0.55, zorder=3, linewidths=0)
    labels = {"CONCLUIDO": "concluído", "EM EXECUCAO": "em execução", "PLANEJADO": "planejado"}
    for status, color in colors.items():
        ax.plot([], [], color=color, linewidth=3, label=f"Recape {labels[status]}")
    ax.scatter([], [], s=12, color="#F0F6FC", label="Notificação")
    ax.plot([], [], color="#2B3A52", linewidth=1.2, label="Malha viária sintética")
    legend = ax.legend(loc="lower right", frameon=True, facecolor="#111A2B", edgecolor="#2B3A52", labelcolor="#C9D1D9", fontsize=8)
    ax.set_title("Cidade sintética do demo — recapes roteados pelo pipeline oficial", color="#E6EDF3", fontsize=11, loc="left")
    ax.set_aspect("equal"); ax.axis("off")
    fig.tight_layout()
    fig.savefig(output, facecolor=fig.get_facecolor())


if __name__ == "__main__":
    render(Path(sys.argv[1]), Path(sys.argv[2]))
