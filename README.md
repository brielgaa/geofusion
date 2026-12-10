# GeoFusion

Operational geospatial reconstruction, audit and resurfacing intelligence platform.

GeoFusion resolves inconsistent street records, reconstructs resurfacing segments against São Paulo's road network, validates geometry through independent evidence, and exposes the result through an operational dashboard.

[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![CI](https://github.com/brielgaa/geofusion/actions/workflows/ci.yml/badge.svg)](https://github.com/brielgaa/geofusion/actions/workflows/ci.yml)

> Public-release note: operational inputs, generated outputs, caches and review artifacts are intentionally excluded from the repository. See [the local data boundary](data/README.md) before running a public copy. A reproducible [synthetic dataset](docs/synthetic-demo.md) lets anyone run the full pipeline and dashboard; every metric published here comes from it.

![Synthetic city: resurfacing records routed by the official pipeline](docs/img/demo/00-cidade-sintetica.png)

## What it does

GeoFusion is an evidence-driven operational system that:

- normalizes resurfacing and notification records;
- resolves streets using exact, alias, fuzzy, contextual and geographic evidence;
- reconstructs route segments over a road graph;
- keeps official geometry separate from shadow reconstruction;
- validates candidates through independent geometry evidence;
- audits boundary and street-name contradictions;
- preserves provenance, confidence and warnings;
- provides street, number, coordinate, record, surface and protection lookups.

The product is not presented as an AI project, a generic dashboard or an academic prototype. Its focus is geospatial engineering, data reconciliation, validation and operational auditability.

## Why this problem is hard

Operational records rarely describe a road segment in a single consistent language. They may contain abbreviated or misspelled names, missing or conflicting `De`/`Até` boundaries, incomplete geometry, different coordinate systems, disconnected road-network components, and source snapshots that disagree.

GeoFusion therefore treats matching as an evidence problem rather than a simple fuzzy-string search. A candidate can carry method, confidence, token coverage, geographic distance, topology status, boundary evidence, warnings and review requirements. Ambiguity remains visible instead of being silently promoted.

## Architecture

```mermaid
flowchart LR
    A[Operational records] --> B[Normalization and ETL]
    B --> C[Street resolution]
    C --> D[Road graph]
    D --> E[Route reconstruction]
    E --> F[Independent geometry validation]
    F --> G[Boundary and name audits]
    G --> H[Consensus evidence]
    H --> I[Operational services]
    I --> J[Streamlit dashboard]
```

The official ETL remains separate from diagnostic, shadow and human-review outputs. The dashboard consumes the operational layer without promoting shadow evidence into the official resurfacing dataset.

## Geometry confidence model

| Tier | Meaning | Operational interpretation |
| --- | --- | --- |
| **Official** | Geometry is present in the official resurfacing source. | The source geometry is shown as official. |
| **Shadow · high / medium** | A reconstructed candidate has stronger diagnostic evidence. | Useful for investigation; never equivalent to official geometry. |
| **Estimated** | A candidate is available, but evidence is insufficient for a stronger tier. | Visible with uncertainty and provenance. |
| **Unresolved** | No usable geometry was promoted for the record. | The absence is preserved as a result. |

Shadow quality and Consensus are separate evidence streams. Consensus remains shadow-only in the current release: no official promotions were applied.

## Operational dashboard

The dashboard includes:

- **Home** — collection summary, geometry tiers, protection status and search entry point;
- **Consulta de Via** — street, number, coordinate or resurfacing-ID lookup with explicit alternatives;
- **Proteção de Recapes** — `ACTIVE`, `EXPIRING_SOON`, `EXPIRED` and `UNKNOWN_DATE` queues;
- **Mapa** — quality and protection layers with operational filters;
- **Auditoria** — official, reconstruction, validator, boundary/name and Consensus evidence;
- **Qualidade** — deterministic aggregates from the loaded artifacts;
- **Pipeline / Sobre** — technical flow, artifacts, limitations and product guardrails.

See [Operational Dashboard](docs/operational-dashboard.md) for the page-level contracts.

## Results

All values below come from the [synthetic demo dataset](docs/synthetic-demo.md) (default seed, 109 resurfacing records, 900 notifications, 410 road segments). Operational counts are deliberately not published.

| Layer | Metric | Synthetic result |
| --- | --- | ---: |
| Routing | Records with the expected routing outcome | 99.1% |
| Routing | Geometry recall where a valid geometry exists | 98.9% |
| Routing | Geometries produced where none should exist | 0 |
| Routing | Median Hausdorff distance to the true geometry | 0.01 m |
| Reconciliation | Links to a resurfacing record on the correct street | 100.0% |
| Reconciliation | Notifications on streets without resurfacing correctly left unlinked | 100.0% |
| Reconciliation | Links to the exact record covering the notification's block | 46.9% |
| Shadow | Estimates without a valid geometry rejected by the validator | 100% |

The reconciliation is street-level by design (fuzzy name plus postal code or a 300 m radius), so a link does not prove that the notification's own block was resurfaced. The scenarios are designed, not sampled from reality: the numbers show that the code behaves as specified, not real-world accuracy. See [the demo documentation](docs/synthetic-demo.md) for the scenario list and limitations.

GeoFusion classifies every resurfacing record into one mutually exclusive operational quality tier:

| Operational quality tier | Meaning |
| --- | --- |
| Official geometry | Geometry taken from the official road-network source |
| Shadow · high / medium | Reconstructed geometry supported by independent evidence; never promoted automatically |
| Estimated | Approximate geometry with insufficient independent support |
| Unresolved | No defensible geometry |

`Official + shadow high/medium` is a stronger evidence grouping, not a claim of official coverage. Protection status uses the explicit resurfacing completion date when available. Notification receipt dates are never substituted as execution dates.

| Home | Street lookup |
| --- | --- |
| ![Home](docs/img/demo/01-home.png) | ![Street lookup](docs/img/demo/02-consulta-de-via.png) |
| **Audit** | **Quality** |
| ![Audit](docs/img/demo/04-auditoria.png) | ![Quality](docs/img/demo/05-qualidade.png) |

Screenshots taken from the dashboard running on the synthetic workspace.

## Consensus evidence

The Consensus layer runs in `SHADOW_ONLY` mode and records no official promotions. Each record receives one of `CONSENSUS_HIGH`, `CONSENSUS_MEDIUM`, `CONFLICTING_EVIDENCE`, `INSUFFICIENT_EVIDENCE` or `REJECTED_BY_CONSENSUS`.

The Consensus layer is deliberately not conflated with the geometry-quality shadow layer. Read [Consensus Evidence](docs/consensus-evidence.md) for its evidence families and limitations.

## Performance

GeoFusion uses a persisted SQLite text index for the street lookup path. It contains 217,212 segments and is approximately 53.4 MB. Geometry WKB remains lazy for textual lookup; coordinate lookup keeps the separate spatial path.

| Metric | Before | After |
| --- | ---: | ---: |
| Cold street + number | ~20.01 s | ~2.20 ms |
| Process total for street + number | ~21.76 s | ~1.30 s |
| RSS after street + number | ~765.6 MB | ~114.3 MB |
| Semantic equivalence sample | — | 1,000 / 1,000 |

Coordinate lookup is intentionally not represented as a text-index speedup: the measured spatial path remains approximately 19 seconds because it initializes the heavier spatial resources.

See [Operational Performance](docs/operational-performance.md) for the benchmark, equivalence audit and deterministic index-build procedure.

## Tech stack

Python, Pandas, GeoPandas, Shapely, PyProj, NetworkX, RapidFuzz, SQLite, Streamlit, PyDeck and Pytest.

## Quick start

The repository is tested on Python 3.11.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q -m "not private_data"
```

### Run the synthetic demo

```bash
python demo/run_demo.py
python -m streamlit run demo/workspace/dashboard/app.py
```

The demo generates the synthetic city, runs the official pipeline, the lookup index and the shadow layers inside the disposable `demo/workspace/`, and writes the metrics to `demo/workspace/demo_metrics.json`. It never touches the repository's `data/` directory.

### Run on local operational data

With source files under `data/raw/`, run the official pipeline and build the persisted text index:

```bash
python src/transform.py
python -m src.operational.build_lookup_index --root . --benchmark
python -m streamlit run dashboard/app.py
```

With the complete local dataset available, `python -m pytest -q` also runs the tests marked `private_data`.

## Data requirements

Operational inputs are not shipped. A complete local run expects source files under `data/raw/` and generated artifacts under `data/processed/` and `data/cache/`. Those directories may contain addresses, coordinates, work-order identifiers, internal source extracts, downloaded images, checkpoints or human-review decisions.

Do not copy those directories into a public repository. For a public, reproducible run, use the [synthetic demo dataset](docs/synthetic-demo.md) instead.

## Repository structure

```text
geofusion/
├── dashboard/          Streamlit operational product
├── src/                geospatial, audit and operational engines
│   ├── operational/    persisted lookup and operational services
├── tests/              regression and semantic tests
├── demo/               synthetic dataset generator, demo runner and metrics
├── docs/               architecture, operations and evidence notes
├── data/config/        tracked configuration
└── data/               local inputs and generated artifacts; not public
```

## Validation

- Public CI runs the full test suite except tests marked `private_data`, which require local operational artifacts and are intentionally deselected.
- CI runs the complete pipeline end to end on the synthetic dataset and asserts minimum routing and reconciliation results against its ground truth. Metrics are computed only after integrity checks on every join (missing, duplicated or unknown identifiers fail the run).
- CI checks that no data files or generated artifacts are versioned and scans the full history for secrets.
- Python modules compile successfully with `compileall`.
- The persisted index has a valid metadata contract and deterministic build artifacts.
- The lookup equivalence sample is 1,000 / 1,000 with zero mismatches.
- Protected-core hashes remain unchanged across the operational dashboard work.

Validation is evidence about the tested artifacts and scenarios. It is not a claim of 100% accuracy or universal production readiness.

## Limitations

- Official geometry covers only part of the resurfacing records; reconstructed tiers are not official geometry.
- Estimated geometry is not equivalent to independently validated geometry.
- Execution date is not universally available; notification receipt is not treated as execution.
- Coordinate lookups initialize heavier spatial resources than text lookups.
- Operational datasets may not be redistributable.
- The synthetic city is a regular grid; it does not reproduce every irregularity of a real road network.

## Documentation

- [Synthetic demo dataset](docs/synthetic-demo.md)
- [Architecture](docs/architecture.md)
- [Data flow](docs/data-flow.md)
- [Running](docs/running.md)
- [Operational dashboard](docs/operational-dashboard.md)
- [Operational performance](docs/operational-performance.md)
- [Consensus evidence](docs/consensus-evidence.md)
- [Consensus calibration](docs/consensus-calibration.md)
- [Geometry validation](docs/geometry-validation.md)
- [Boundary contradiction audit](docs/boundary-contradictions.md)
- [Boundary name recovery](docs/boundary-name-recovery.md)

## License

No software license is currently provided.
