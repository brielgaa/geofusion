"""Gerador determinístico da base sintética do GeoFusion.

Cria uma cidade fictícia com malha viária no esquema dos segmentos de
logradouro do GeoSampa, uma planilha de recapeamentos e duas fontes de
notificações nos formatos esperados por ``src/transform.py``. Também grava o
gabarito (ground truth) de cada registro, para que as métricas do demo sejam
calculadas contra o resultado correto conhecido.

Nenhum dado real é usado. Os nomes de logradouros são inventados, os CEPs usam
o prefixo ``00`` (inexistente nos Correios) e as coordenadas ficam numa área
arbitrária dentro dos limites aceitos pelo pipeline.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
from pyproj import Transformer
from shapely.geometry import LineString, mapping
from shapely.ops import linemerge

GENERATOR_VERSION = "1.0.0"
DEFAULT_SEED = 20261210
REFERENCE_DATE = date(2026, 6, 30)
CRS_METRIC = "EPSG:31983"

# Origem arbitrária (UTM 23S) dentro dos limites aceitos por coordenada_valida().
ORIGIN_E = 323_400.0
ORIGIN_N = 7_351_880.0
ROW_SPACING = 140.0
COLUMN_SPACING = 110.0

TO_LL = Transformer.from_crs(CRS_METRIC, "EPSG:4326", always_xy=True)

HORIZONTAL_STREETS = [
    "Avenida das Palmeiras",
    "Rua dos Jequitibás",
    "Avenida Professor Otávio Lacerda",
    "Rua das Hortênsias",
    "Avenida Engenheiro Caio Vilela",
    "Rua Doutor Mauro Teixeira",
    "Rua Santa Inês do Vale",
    "Avenida General Abreu Lins",
    "Rua das Violetas",
    "Avenida Deputado Nestor Galvão",
    "Rua dos Pinheiros-Bravos",
    "Rua Professora Lúcia Arantes",
    "Rua dos Tucanos",
    "Avenida Presidente Álvaro Mendes",
]
VERTICAL_STREETS = [
    "Rua das Acácias",
    "Rua dos Ipês",
    "Rua Padre Benedito Lemos",
    "Rua Coronel Firmino Prado",
    "Rua das Orquídeas",
    "Rua São Joaquim da Serra",
    "Rua Capitão Elói Matos",
    "Rua dos Cedros",
    "Rua Deputado Raul Fontes",
    "Rua das Bromélias",
    "Rua dos Sabiás",
    "Rua Engenheiro Tomás Valença",
    "Rua das Camélias",
    "Rua Doutor Elias Moretti",
    "Rua das Gardênias",
    "Rua Professor Hélio Batista",
]
GAP_STREET = "Rua dos Cedros"          # interrompida entre as linhas 3 e 4
GAP_AFTER_ROW = 3
DEAD_END_STREET = "Rua das Bromélias"  # termina na linha 4
DEAD_END_LAST_ROW = 4
HOMONYM_STREET = "Travessa das Acácias"  # normaliza igual a "Rua das Acácias"
# Vias sem nenhum recape: notificações nelas devem ficar sem cobertura.
NO_RECAPE_STREETS = ["Rua das Gardênias", "Rua dos Tucanos", "Rua Professor Hélio Batista",
                     "Avenida Presidente Álvaro Mendes", "Rua das Violetas"]
UNKNOWN_STREETS = ["Rua das Samambaias", "Avenida Doutor Heitor Paiva", "Rua dos Girassóis"]

ABBREVIATIONS = {
    "Avenida": "Av.", "Rua": "R.", "Travessa": "Tv.", "Professor": "Prof.", "Engenheiro": "Eng.",
    "Doutor": "Dr.", "Santa": "Sta.", "General": "Gen.", "Padre": "Pe.", "Coronel": "Cel.",
    "São": "S.", "Capitão": "Cap.", "Deputado": "Dep.", "Presidente": "Pres.", "Professora": "Profa.",
}

ROUTE_SCENARIOS = {
    "CLEAN": 0.40,
    "ABBREVIATED": 0.14,
    "TYPO": 0.10,
    "FULL_EXTENT": 0.03,
    "TO_END_OF_STREET": 0.04,
    "NON_CROSSING": 0.06,
    "UNKNOWN_STREET": 0.05,
    "GAP": 0.04,
    "EXTENT_MISMATCH": 0.06,
    "HOMONYM": 0.03,
    "GEOSAMPA_NAME_ONLY": 0.05,
}
EXPECTED_ROUTE_STATUS = {
    "CLEAN": {"OK"},
    "ABBREVIATED": {"OK"},
    "TYPO": {"OK"},
    "FULL_EXTENT": {"TODA_EXTENSAO"},
    "TO_END_OF_STREET": {"OK", "OK_FORA_EXTENSAO"},
    "NON_CROSSING": {"SEM_INTERSECAO_DE", "SEM_RUA_DE"},
    "UNKNOWN_STREET": {"SEM_RUA_GEOM"},
    "GAP": {"SEM_CAMINHO"},
    "EXTENT_MISMATCH": {"OK_FORA_EXTENSAO"},
    "HOMONYM": {"OK"},
    "GEOSAMPA_NAME_ONLY": {"OK"},
}
EXPECT_GEOMETRY = {"CLEAN", "ABBREVIATED", "TYPO", "FULL_EXTENT", "TO_END_OF_STREET", "EXTENT_MISMATCH", "HOMONYM", "GEOSAMPA_NAME_ONLY"}

NOTIFICATION_NAME_VARIANTS = {"EXACT": 0.45, "ABBREVIATED": 0.25, "UPPER_NO_ACCENT": 0.15, "TYPO": 0.10, "WITH_NUMBER_SUFFIX": 0.05}


@dataclass
class Segment:
    identifier: str
    street: str
    codlog: str
    order: int
    geometry: LineString
    cep: str
    even: tuple[int, int]
    odd: tuple[int, int]
    row_col: tuple[int, int]


@dataclass
class Street:
    name: str
    codlog: str
    orientation: str
    index: int
    segments: list[Segment] = field(default_factory=list)


def _strip_accents(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def _jitter_line(rng: random.Random, start: tuple[float, float], end: tuple[float, float]) -> LineString:
    """Linha com um vértice intermediário levemente deslocado (vias não são retas perfeitas)."""
    mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy) or 1.0
    offset = rng.uniform(-2.5, 2.5)
    return LineString([start, (mx - dy / length * offset, my + dx / length * offset), end])


def _node(row: int, col: int) -> tuple[float, float]:
    return (round(ORIGIN_E + col * COLUMN_SPACING, 2), round(ORIGIN_N + row * ROW_SPACING, 2))


def build_network(rng: random.Random) -> list[Street]:
    streets: list[Street] = []
    rows, cols = len(HORIZONTAL_STREETS), len(VERTICAL_STREETS)
    codlog_seq = 90001
    for row, name in enumerate(HORIZONTAL_STREETS):
        street = Street(name, f"{codlog_seq:05d}", "H", row)
        codlog_seq += 1
        for col in range(cols - 1):
            order = col + 1
            geometry = _jitter_line(rng, _node(row, col), _node(row, col + 1))
            street.segments.append(Segment(
                identifier=f"SYN-{street.codlog}-{order:02d}", street=name, codlog=street.codlog, order=order,
                geometry=geometry, cep=f"00{100 + row:03d}-{order:03d}",
                even=(order * 100 + 2, order * 100 + 98), odd=(order * 100 + 1, order * 100 + 99), row_col=(row, col),
            ))
        streets.append(street)
    for col, name in enumerate(VERTICAL_STREETS):
        street = Street(name, f"{codlog_seq:05d}", "V", col)
        codlog_seq += 1
        last_row = DEAD_END_LAST_ROW if name == DEAD_END_STREET else rows - 1
        for row in range(last_row):
            if name == GAP_STREET and row == GAP_AFTER_ROW:
                continue
            order = row + 1
            geometry = _jitter_line(rng, _node(row, col), _node(row + 1, col))
            street.segments.append(Segment(
                identifier=f"SYN-{street.codlog}-{order:02d}", street=name, codlog=street.codlog, order=order,
                geometry=geometry, cep=f"00{200 + col:03d}-{order:03d}",
                even=(order * 100 + 2, order * 100 + 98), odd=(order * 100 + 1, order * 100 + 99), row_col=(row, col),
            ))
        streets.append(street)
    # Homônimo: via curta, desconectada, a leste da malha, com outro codlog.
    homonym = Street(HOMONYM_STREET, f"{codlog_seq:05d}", "V", cols + 2)
    x = ORIGIN_E + (cols + 2) * COLUMN_SPACING
    for k in range(2):
        start = (round(x, 2), round(ORIGIN_N + k * ROW_SPACING, 2))
        end = (round(x, 2), round(ORIGIN_N + (k + 1) * ROW_SPACING, 2))
        homonym.segments.append(Segment(
            identifier=f"SYN-{homonym.codlog}-{k + 1:02d}", street=HOMONYM_STREET, codlog=homonym.codlog, order=k + 1,
            geometry=_jitter_line(rng, start, end), cep=f"00300-{k + 1:03d}",
            even=((k + 1) * 100 + 2, (k + 1) * 100 + 98), odd=((k + 1) * 100 + 1, (k + 1) * 100 + 99), row_col=(k, cols + 2),
        ))
    streets.append(homonym)
    return streets


def network_feature_collection(streets: list[Street]) -> dict:
    features = []
    for street in streets:
        for segment in street.segments:
            features.append({
                "type": "Feature",
                "id": segment.identifier,
                "geometry": mapping(segment.geometry),
                "properties": {
                    "cd_identificador": segment.identifier,
                    "codlog": segment.codlog,
                    "nm_logradouro": segment.street.upper(),
                    "cd_numero_ordem_segmento": str(segment.order),
                    "cd_numero_inicial_par": segment.even[0],
                    "cd_numero_final_par": segment.even[1],
                    "cd_numero_inicial_impar": segment.odd[0],
                    "cd_numero_final_impar": segment.odd[1],
                    "cd_cep": segment.cep,
                    "tx_fonte": "SINTETICO",
                },
            })
    return {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": CRS_METRIC}}, "features": features}


def _abbreviate(name: str) -> str:
    words = name.split()
    return " ".join(ABBREVIATIONS.get(word, word) for word in words)


def _typo(rng: random.Random, name: str) -> str:
    """Troca duas letras adjacentes de uma palavra longa, preservando o prefixo do logradouro."""
    words = name.split()
    candidates = [i for i, w in enumerate(words) if len(w) >= 6 and i > 0]
    if not candidates:
        return name
    i = rng.choice(candidates)
    word = words[i]
    p = rng.randrange(1, len(word) - 2)
    words[i] = word[:p] + word[p + 1] + word[p] + word[p + 2:]
    return " ".join(words)


def street_name_variant(rng: random.Random, name: str, kind: str) -> str:
    if kind == "EXACT":
        return name
    if kind == "ABBREVIATED":
        return _abbreviate(name)
    if kind == "UPPER_NO_ACCENT":
        return _strip_accents(name).upper()
    if kind == "TYPO":
        return _typo(rng, name)
    if kind == "WITH_NUMBER_SUFFIX":
        return f"{name}, {rng.randrange(10, 900)}"
    raise ValueError(kind)


def _weighted(rng: random.Random, weights: dict[str, float]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys], k=1)[0]


def _ll(x: float, y: float) -> tuple[float, float]:
    lon, lat = TO_LL.transform(x, y)
    return lat, lon


def _street_nodes(street: Street) -> set[tuple[float, float]]:
    return {tuple(round(c, 2) for c in coord) for seg in street.segments for coord in (seg.geometry.coords[0], seg.geometry.coords[-1])}


def _boundary_node(street: Street, boundary: int) -> tuple[float, float]:
    return _node(street.index, boundary) if street.orientation == "H" else _node(boundary, street.index)


def _cross_street(streets_by_orientation: dict[str, list[Street]], street: Street, boundary: int) -> Street:
    other = "V" if street.orientation == "H" else "H"
    return next(s for s in streets_by_orientation[other] if s.index == boundary)


def _cross_street_name(streets_by_orientation: dict[str, list[Street]], street: Street, boundary: int) -> str:
    """Nome da transversal no limite ``boundary`` (índice de nó) da via."""
    other = "V" if street.orientation == "H" else "H"
    return next(s.name for s in streets_by_orientation[other] if s.index == boundary)


def _merge(segments: list[Segment]) -> LineString:
    merged = linemerge([s.geometry for s in segments])
    return merged if isinstance(merged, LineString) else LineString([c for s in segments for c in s.geometry.coords])


def build_recapes(rng: random.Random, streets: list[Street], count: int) -> list[dict]:
    by_orientation = {"H": [s for s in streets if s.orientation == "H" and s.name != HOMONYM_STREET],
                      "V": [s for s in streets if s.orientation == "V" and s.name != HOMONYM_STREET]}
    gridded = [s for s in by_orientation["H"] + by_orientation["V"] if s.name not in NO_RECAPE_STREETS]
    occupied: dict[str, set[int]] = {}
    records: list[dict] = []
    quotas = {name: max(1, round(weight * count)) for name, weight in ROUTE_SCENARIOS.items()}
    quotas["CLEAN"] += count - sum(quotas.values())
    plan = [name for name, quota in quotas.items() for _ in range(quota)]
    rng.shuffle(plan)
    # Cenários que exigem vias livres são posicionados primeiro.
    pending = sorted(plan, key=lambda name: name not in ("FULL_EXTENT", "TO_END_OF_STREET"))
    attempts = 0
    while pending and attempts < count * 200:
        attempts += 1
        scenario = pending.pop(0)
        if scenario == "GAP":
            street = next(s for s in gridded if s.name == GAP_STREET)
            start_node, end_node = rng.randint(1, GAP_AFTER_ROW), rng.randint(GAP_AFTER_ROW + 1, len(HORIZONTAL_STREETS) - 2)
        else:
            street = (next(s for s in gridded if s.name == "Rua das Acácias") if scenario == "HOMONYM"
                      else rng.choice(gridded))
            orders = [s.order for s in street.segments]
            if street.name == GAP_STREET:
                orders = [o for o in orders if o <= GAP_AFTER_ROW]
            if not orders:
                pending.append(scenario)
                continue
            first = rng.choice(orders)
            span = rng.randint(1, 2)
            start_node, end_node = first - 1, min(first - 1 + span, max(orders))
            if start_node >= end_node:
                pending.append(scenario)
                continue
        if scenario == "TO_END_OF_STREET":
            # Começa perto do início da via para que "até o fim" tenha uma única leitura pela extensão.
            if street.name == GAP_STREET:
                pending.append(scenario)
                continue
            start_node = rng.randint(0, 1)
            end_node = start_node + 1
        blocks = set(range(start_node + 1, end_node + 1))
        if scenario in EXPECT_GEOMETRY and scenario != "FULL_EXTENT":
            # As transversais citadas precisam cruzar a via de fato (vias sem saída não cruzam todas as linhas).
            needed = [start_node] if scenario == "TO_END_OF_STREET" else [start_node, end_node]
            if any(_boundary_node(street, b) not in _street_nodes(_cross_street(by_orientation, street, b)) for b in needed):
                pending.append(scenario)
                continue
        if scenario not in ("GAP", "UNKNOWN_STREET", "NON_CROSSING") and occupied.get(street.name, set()) & blocks:
            pending.append(scenario)
            continue
        if scenario == "FULL_EXTENT":
            if occupied.get(street.name) or street.name in (GAP_STREET, "Rua das Acácias"):
                pending.append(scenario)
                continue
            blocks = {s.order for s in street.segments}
        segments = [s for s in street.segments if s.order in blocks]
        if scenario in EXPECT_GEOMETRY and not segments:
            pending.append(scenario)
            continue
        geometry = _merge(segments) if segments else None
        true_length = geometry.length if geometry is not None else rng.uniform(150, 400)

        via_name = street.name
        de = _cross_street_name(by_orientation, street, start_node)
        ate = _cross_street_name(by_orientation, street, end_node)
        logradouro_geosampa = street.name.upper()
        extent = true_length * rng.uniform(0.95, 1.05)
        if scenario == "ABBREVIATED":
            via_name = _abbreviate(street.name)
            de, ate = _abbreviate(de), _abbreviate(ate)
            logradouro_geosampa = ""
        elif scenario == "TYPO":
            via_name = _typo(rng, street.name)
            logradouro_geosampa = ""
        elif scenario == "FULL_EXTENT":
            de, ate = "TODA EXTENSÃO", "TODA EXTENSÃO"
        elif scenario == "TO_END_OF_STREET":
            last = max(s.order for s in street.segments)
            if occupied.get(street.name, set()) & set(range(start_node + 1, last + 1)):
                pending.append(scenario)
                continue
            blocks = set(range(start_node + 1, last + 1))
            segments = [s for s in street.segments if s.order in blocks]
            geometry = _merge(segments)
            true_length = geometry.length
            extent = true_length * rng.uniform(0.95, 1.05)
            ate = "ATÉ O FIM DA VIA"
        elif scenario == "NON_CROSSING":
            parallel = [s for s in by_orientation[street.orientation] if s.name != street.name]
            de = rng.choice(parallel).name
            geometry, segments = None, []
        elif scenario == "UNKNOWN_STREET":
            via_name = rng.choice(UNKNOWN_STREETS)
            logradouro_geosampa = ""
            geometry, segments = None, []
        elif scenario == "GAP":
            geometry, segments = None, []
        elif scenario == "EXTENT_MISMATCH":
            extent = true_length * rng.choice([0.45, 1.7, 2.1])
        elif scenario == "HOMONYM":
            logradouro_geosampa = ""
            via_name = "Rua das Acacias"
        elif scenario == "GEOSAMPA_NAME_ONLY":
            via_name = ""

        if scenario in EXPECT_GEOMETRY:
            occupied.setdefault(street.name, set()).update(blocks)

        status = rng.choices(["CONCLUIDO", "EM EXECUCAO", "PLANEJADO"], weights=[0.55, 0.15, 0.30])[0]
        created = REFERENCE_DATE - timedelta(days=rng.randint(120, 700))
        finished = None
        if status == "CONCLUIDO":
            finished = created + timedelta(days=rng.randint(15, 110))
            if finished > REFERENCE_DATE:
                finished = REFERENCE_DATE - timedelta(days=rng.randint(1, 30))
        midpoint = geometry.interpolate(0.5, normalized=True) if geometry is not None else (
            street.segments[0].geometry.interpolate(0.5, normalized=True))
        lat, lon = _ll(midpoint.x, midpoint.y)
        identifier = f"DEMO-R{len(records) + 1:04d}"
        records.append({
            "row": {
                "id": identifier,
                "Recurso": rng.choice(["Programa Demo de Recapeamento", "Contrato Demo 01", "Contrato Demo 02"]),
                "Status": status,
                "Data Término": finished.strftime("%d/%m/%Y") if finished else "",
                "Via": via_name,
                "De": de,
                "Até": ate,
                "Logradouro Geosampa": logradouro_geosampa,
                "Subprefeitura": "SUBPREFEITURA DEMO NORTE" if midpoint.y > ORIGIN_N + 3.5 * ROW_SPACING else "SUBPREFEITURA DEMO SUL",
                "Extensão (m)": round(extent, 1),
                "Área (m²)": round(extent * rng.uniform(7.0, 11.0), 1),
                "Revestimento": rng.choice(["CBUQ", "CBUQ FRESADO", "MICRORREVESTIMENTO"]),
                "Ativo?": "Sim",
                "Data Criação": created.strftime("%d/%m/%Y"),
                "Data Última Atualização": (finished or created + timedelta(days=rng.randint(1, 60))).strftime("%d/%m/%Y"),
                "Ponto Geometria": f"{lat:.6f}, {lon:.6f}",
            },
            "truth": {
                "id": identifier,
                "scenario": scenario,
                "true_street": street.name if scenario not in ("UNKNOWN_STREET",) else "",
                "true_codlog": street.codlog if scenario not in ("UNKNOWN_STREET",) else "",
                "true_blocks": ";".join(str(b) for b in sorted(blocks)) if scenario in EXPECT_GEOMETRY else "",
                "expected_status": "|".join(sorted(EXPECTED_ROUTE_STATUS[scenario])),
                "expects_geometry": scenario in EXPECT_GEOMETRY,
                "true_length_m": round(true_length, 2) if scenario in EXPECT_GEOMETRY else "",
                "true_wkt": geometry.wkt if geometry is not None and scenario in EXPECT_GEOMETRY else "",
                "status": status,
            },
        })
    return records


def _block_index(streets: list[Street], recapes: list[dict]) -> dict[tuple[str, int], str]:
    index = {}
    for record in recapes:
        truth = record["truth"]
        if truth["expects_geometry"] and truth["true_blocks"]:
            for block in truth["true_blocks"].split(";"):
                index[(truth["true_street"], int(block))] = truth["id"]
    return index


def build_notifications(rng: random.Random, streets: list[Street], recapes: list[dict], count: int) -> list[dict]:
    covered = _block_index(streets, recapes)
    all_segments = [s for street in streets if street.name != HOMONYM_STREET for s in street.segments]
    covered_segments = [s for s in all_segments if (s.street, s.order) in covered]
    uncovered_segments = [s for s in all_segments if (s.street, s.order) not in covered]
    notifications = []
    base = datetime(REFERENCE_DATE.year, REFERENCE_DATE.month, REFERENCE_DATE.day, 8, 0, 0)
    for n in range(count):
        on_covered = rng.random() < 0.6 and covered_segments
        segment = rng.choice(covered_segments if on_covered else uncovered_segments)
        position = rng.uniform(0.1, 0.9)
        point = segment.geometry.interpolate(position, normalized=True)
        noise = rng.uniform(3, 35)
        angle = rng.uniform(0, 2 * math.pi)
        lat, lon = _ll(point.x + noise * math.cos(angle), point.y + noise * math.sin(angle))
        number_low, number_high = segment.even if rng.random() < 0.5 else segment.odd
        number = rng.randrange(number_low, number_high + 1, 2)
        kind = _weighted(rng, NOTIFICATION_NAME_VARIANTS)
        street_text = street_name_variant(rng, segment.street, kind)
        has_coordinates = rng.random() >= 0.08
        has_cep = rng.random() >= 0.15
        source = "SGZ_CONVIAS" if rng.random() < 0.55 else "SGZ_156"
        received = base - timedelta(days=rng.randint(0, 540), minutes=rng.randint(0, 600))
        notifications.append({
            "source": source,
            "numero_os": f"DEMO-{'C' if source == 'SGZ_CONVIAS' else 'S'}{n + 1:05d}",
            "street_text": street_text,
            "number": number,
            "cep": segment.cep if has_cep else "",
            "lat": lat if has_coordinates else None,
            "lon": lon if has_coordinates else None,
            "regional": "SUBPREFEITURA DEMO NORTE" if point.y > ORIGIN_N + 3.5 * ROW_SPACING else "SUBPREFEITURA DEMO SUL",
            "received": received,
            "service": rng.choice(["TAPA-BURACO", "RECOMPOSICAO DE PAVIMENTO", "NIVELAMENTO DE TAMPAO", "AFUNDAMENTO DE PISTA"]),
            "status": rng.choice(["ABERTA", "EM ATENDIMENTO", "ENCERRADA"]),
            "truth": {
                "numero_os": f"DEMO-{'C' if source == 'SGZ_CONVIAS' else 'S'}{n + 1:05d}",
                "fonte": source,
                "true_street": segment.street,
                "true_block": segment.order,
                "true_recape_id": covered.get((segment.street, segment.order), ""),
                "name_variant": kind,
                "has_coordinates": has_coordinates,
                "has_cep": has_cep,
                "coordinate_noise_m": round(noise, 1),
            },
        })
    return notifications


def _legacy_coordinate(value: float) -> str:
    """Formato legado do Convias: inteiro sem separador decimal (dois dígitos inteiros)."""
    digits = f"{abs(value):.6f}".replace(".", "")
    return ("-" if value < 0 else "") + digits


def write_dataset(workspace: Path, seed: int = DEFAULT_SEED, recapes: int = 110, notifications: int = 900) -> dict:
    """Gera todos os arquivos dentro de ``workspace`` e devolve o manifesto."""
    rng = random.Random(seed)
    streets = build_network(rng)
    recape_records = build_recapes(rng, streets, recapes)
    notification_records = build_notifications(rng, streets, recape_records, notifications)

    raw = workspace / "data" / "raw"
    cache = workspace / "data" / "cache"
    truth_dir = workspace / "data" / "synthetic_truth"
    for directory in (raw, cache, truth_dir):
        directory.mkdir(parents=True, exist_ok=True)

    network_path = cache / "geosampa_segmento_logradouro.geojson"
    network_path.write_text(json.dumps(network_feature_collection(streets), ensure_ascii=False), encoding="utf-8")

    recape_frame = pd.DataFrame([r["row"] for r in recape_records])
    recape_path = raw / "recape.xlsx"
    recape_frame.to_excel(recape_path, index=False)

    convias = [n for n in notification_records if n["source"] == "SGZ_CONVIAS"]
    sgz156 = [n for n in notification_records if n["source"] == "SGZ_156"]
    with (raw / "sgz_convias.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="|")
        writer.writerow(["Nº Processo", "Nº de OS", "Tipo de Serviço", "CEP", "Rua", "Número", "Latitude", "Longitude",
                         "Prefeitura Regional", "Data Recebimento", "Executora", "Permissionaria", "Priorização", "Status"])
        for i, n in enumerate(convias):
            legacy = i % 4 == 0
            lat = "" if n["lat"] is None else (_legacy_coordinate(n["lat"]) if legacy else f"{n['lat']:.6f}".replace(".", ","))
            lon = "" if n["lon"] is None else (_legacy_coordinate(n["lon"]) if legacy else f"{n['lon']:.6f}".replace(".", ","))
            writer.writerow([f"PROC-DEMO-{i + 1:05d}", n["numero_os"], n["service"], n["cep"], n["street_text"], n["number"],
                             lat, lon, n["regional"], n["received"].strftime("%d/%m/%Y %H:%M"), "EXECUTORA DEMO",
                             "PERMISSIONARIA DEMO", rng.choice(["ALTA", "MEDIA", "BAIXA"]), n["status"]])
    with (raw / "sgz_156.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="|")
        writer.writerow(["NumeroOS", "TipoServico", "NumeroOrigem", "Justificativa", "CEP", "Endereco", "Numero", "Latitude",
                         "Longitude", "PrefeituraRegional", "DataHoraRecebimento", "UnidadeNegocio", "Polo", "status"])
        for i, n in enumerate(sgz156):
            writer.writerow([n["numero_os"], n["service"], f"156-DEMO-{i + 1:05d}", "", n["cep"], n["street_text"], n["number"],
                             "" if n["lat"] is None else f"{n['lat']:.6f}".replace(".", ","),
                             "" if n["lon"] is None else f"{n['lon']:.6f}".replace(".", ","),
                             n["regional"], n["received"].strftime("%d/%m/%Y %H: %M: %S"), "UNIDADE DEMO", "POLO DEMO", n["status"]])

    pd.DataFrame([r["truth"] for r in recape_records]).to_csv(truth_dir / "recapes_truth.csv", index=False)
    pd.DataFrame([n["truth"] for n in notification_records]).to_csv(truth_dir / "notifications_truth.csv", index=False)

    files = [network_path, recape_path, raw / "sgz_convias.csv", raw / "sgz_156.csv",
             truth_dir / "recapes_truth.csv", truth_dir / "notifications_truth.csv"]
    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "reference_date": REFERENCE_DATE.isoformat(),
        "dataset": "synthetic",
        "counts": {
            "streets": len(streets),
            "segments": sum(len(s.segments) for s in streets),
            "recapes": len(recape_records),
            "notifications": len(notification_records),
            "notifications_convias": len(convias),
            "notifications_156": len(sgz156),
        },
        "scenarios": pd.Series([r["truth"]["scenario"] for r in recape_records]).value_counts().sort_index().to_dict(),
        # recape.xlsx embute data de criação no ZIP; o hash estável usa o conteúdo tabular.
        "content_sha256": {
            path.name: hashlib.sha256(
                recape_frame.to_csv(index=False).encode("utf-8") if path.suffix == ".xlsx" else path.read_bytes()
            ).hexdigest()
            for path in files
        },
    }
    (truth_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
