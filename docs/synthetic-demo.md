# Synthetic demo dataset

GeoFusion's real inputs are operational datasets that cannot be redistributed. The synthetic demo replaces them with a fictitious city so that anyone can run the complete pipeline, open the dashboard and reproduce every metric published in this repository.

**Every number in this document and in the README "Results" section comes from the synthetic dataset. None comes from operational data.**

## Run it

```bash
python -m pip install -r requirements.txt
python demo/run_demo.py
python -m streamlit run demo/workspace/dashboard/app.py
```

`run_demo.py` takes about 10 seconds. It prints a summary and writes `demo/workspace/demo_metrics.json`.

| Option | Default | Effect |
| --- | --- | --- |
| `--seed` | `20261210` | Changes the generated city and records; the same seed always produces the same content |
| `--recapes` | `110` | Target number of resurfacing records |
| `--notifications` | `900` | Number of notifications across the two sources |
| `--skip-shadow` | off | Runs only the official pipeline and the lookup index |
| `--workspace` | `demo/workspace` | Where the isolated copy is created (see the safety rules below) |
| `--metrics-output` | `<workspace>/demo_metrics.json` | Metrics file; must end in `.json` (see the safety rules below) |

Exit codes: `0` success, `1` a mandatory stage failed, `2` a shadow stage failed, `3` the outputs failed the integrity checks and no metrics were written.

## How it is isolated

The demo never reads or writes the repository's `data/` directory, which is where local operational inputs live.

1. `run_demo.py` creates a disposable workspace containing a copy of `src/`, `dashboard/`, `.streamlit/` and `data/config/`.
2. The generator writes the synthetic inputs to the workspace's `data/raw/` and `data/cache/`.
3. Every stage runs inside the workspace. All modules resolve paths relative to their own location, so they only see the workspace.
4. The workspace is recreated on each run. Both paths are validated before anything is written or deleted:
   - the workspace must not be the filesystem root, the home directory, the repository or any of its ancestors;
   - inside the repository, the workspace may only live under `demo/workspace/`;
   - an existing directory is deleted only if it carries the marker file `.geofusion-demo-workspace` created by the demo; symbolic links are judged by their target;
   - `--metrics-output` must end in `.json`, cannot be a symbolic link, cannot point to the repository root or to `src/`, `dashboard/`, `tests/`, `docs/`, `data/`, `demo/` (except `demo/workspace/`), `.git/`, `.github/` or `.streamlit/`, and may overwrite an existing file only if that file is a previous demo metrics file.

No core module was changed to support the demo. The only application change is a label in the dashboard top bar: it shows "Dados sintéticos de demonstração" when `pipeline_run.json` carries `"dataset": "synthetic"`.

## What is generated

`demo/synthetic_city.py` is deterministic: it uses a single seeded `random.Random` and fixed reference date `2026-06-30`.

| Artifact | Format expected by the pipeline | Content |
| --- | --- | --- |
| `data/cache/geosampa_segmento_logradouro.geojson` | GeoSampa road-segment schema, EPSG:31983 | 31 fictitious streets, 410 segments with `codlog`, segment order and even/odd number ranges |
| `data/raw/recape.xlsx` | Resurfacing workbook | ~110 records with `Via`, `De`, `Até`, extent, status, dates and midpoint |
| `data/raw/sgz_convias.csv` | Pipe-separated notification export | ~480 notifications, a quarter of them with the legacy integer coordinate format |
| `data/raw/sgz_156.csv` | Pipe-separated notification export | ~420 notifications with the source's own date format |
| `data/synthetic_truth/*.csv` | Ground truth (not read by the pipeline) | Expected outcome, true street, true blocks and true geometry for every record |
| `data/synthetic_truth/manifest.json` | — | Generator version, seed, counts, scenario mix and content hashes |

The street names are invented. Postal codes use the `00` prefix, which does not exist. The city sits at an arbitrary position inside the coordinate bounds that the pipeline accepts; on a real basemap it will overlap unrelated terrain.

The city includes deliberate structural traps:

- a street interrupted in the middle (two disconnected components with the same name);
- a dead-end street that does not reach every cross street;
- a short "Travessa" whose normalized name collides with a "Rua" elsewhere (homonym);
- five streets with no resurfacing at all.

## Reconciliation scenarios

Each resurfacing record belongs to one scenario with a known expected outcome.

| Scenario | What the record contains | Expected routing status |
| --- | --- | --- |
| `CLEAN` | Exact street and cross streets | `OK` |
| `ABBREVIATED` | `Av.`, `R.`, `Dr.`, `Prof.` and similar abbreviations; no GeoSampa name | `OK` |
| `TYPO` | One swapped pair of letters in the street name | `OK` |
| `GEOSAMPA_NAME_ONLY` | Empty `Via`; only the standardized GeoSampa name | `OK` |
| `HOMONYM` | Street whose normalized name collides with a homonym | `OK` on the correct component |
| `FULL_EXTENT` | `TODA EXTENSÃO` | `TODA_EXTENSAO` |
| `TO_END_OF_STREET` | `ATÉ O FIM DA VIA` | `OK` / `OK_FORA_EXTENSAO` |
| `EXTENT_MISMATCH` | Declared extent 0.45×–2.1× the true length | `OK_FORA_EXTENSAO` |
| `NON_CROSSING` | `De` is a parallel street | `SEM_INTERSECAO_DE` |
| `GAP` | `De` and `Até` on opposite sides of the interruption | `SEM_CAMINHO` |
| `UNKNOWN_STREET` | Street absent from the network | `SEM_RUA_GEOM` |

Notifications are placed on random blocks (60% on resurfaced blocks), offset by 3–35 m, and written with one of five spellings: exact, abbreviated, upper case without accents, with a typo, or with a trailing house number. 8% have no coordinates and 15% have no postal code.

## Metrics

Metrics are computed by `demo/metrics.py` by comparing the pipeline outputs with the ground truth. Values below are for the default seed.

Before any metric is computed, every join between the ground truth and the pipeline outputs is checked: empty, duplicated, missing or unknown identifiers, missing columns, incoherent match fields (`metodo_match` and `id_recape` must agree), unparseable geometries and invalid ground-truth flags stop the computation with `MetricsIntegrityError`. A percentage whose denominator is zero is reported as `null` (undefined), never as 0 or 100.

### Routing of resurfacing records (official layer)

| Metric | Value |
| --- | ---: |
| Records with the expected routing outcome | 99.1% (108/109) |
| Recall of geometry where a valid geometry exists | 98.9% |
| Geometries produced where none should exist | 0 |
| Median overlap between produced and true geometry (3 m buffer) | 100.0% |
| Median Hausdorff distance to the true geometry | 0.01 m |

The single miss is instructive: a typo that crosses a hyphen (`Pinheiro-sBravos`) changes tokenization after punctuation removal, and the fuzzy score falls below the routing threshold. The record ends as `SEM_RUA_GEOM` instead of being routed to a wrong street.

### Notification ↔ resurfacing reconciliation (official layer)

| Metric | Value |
| --- | ---: |
| Notifications linked to some resurfacing record | 87.0% |
| Links to a record on the correct street | 100.0% |
| Notifications on streets without resurfacing correctly left unlinked | 100.0% (116/116) |
| Links to the exact record covering the notification's block | 46.9% |
| Notifications on a resurfaced block linked to that exact record | 67.3% |

The reconciliation is street-level by design: it accepts a fuzzy street-name match, reinforced by a postal code or a coordinate within 300 m of the record's midpoint, and accepts a name-only match above 90. On the synthetic grid, where blocks are 110–140 m long, that radius reaches neighboring blocks. The street-level result is therefore reliable, but a link does not mean that the notification's own block was resurfaced. Block-level confirmation is the job of the geometry layers.

### Shadow layers

| Metric | Value |
| --- | ---: |
| Records that received a shadow estimate | 16 |
| Estimates for records that have no valid geometry, rejected by the geometry validator | 100% (15/15) |
| Official promotions applied by the consensus layer | 0 |

### Other seeds

The default seed is not the most favorable one. Results with three other seeds (same generator, same thresholds):

| Seed | Records | Expected routing outcome | Geometry recall | Wrong geometries | Linked notifications | Street-level precision | Block-level precision | Block-level recall | Shadow estimates rejected correctly |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20261210 (default) | 109 | 99.1% | 98.9% | 0 | 87.0% | 100.0% | 46.9% | 67.3% | 100% (16 estimates) |
| 1 | 107 | 100.0% | 100.0% | 0 | 86.0% | 100.0% | 40.3% | 59.3% | 100% (16) |
| 42 | 109 | 100.0% | 100.0% | 0 | 85.2% | 100.0% | 43.0% | 65.2% | 100% (14) |
| 777 | 106 | 100.0% | 100.0% | 0 | 88.7% | 100.0% | 42.4% | 60.2% | 100% (15) |

The routing miss of the default seed (typo across a hyphen) does not occur in the other seeds because their typos fall elsewhere. Block-level precision varies between 40% and 47%, which confirms that it is a property of the street-level reconciliation, not of a particular sample. The number of records varies (106–110 requested) because some scenarios need free blocks or specific streets and the generator gives up on a scenario that it cannot place.

### Runtime

Measured in the development environment (2 vCPUs, Python 3.11):

| Seed | Generation | Pipeline stages (sum of 7) | Slowest stage | Wall time of `run_demo.py` |
| ---: | ---: | ---: | --- | ---: |
| 20261210 | 0.2 s | 8.0 s | shadow geometry validation (1.4 s) | 8.8–9.4 s |
| 1 | 1.0 s | 7.2 s | shadow geometry validation (1.3 s) | 8.7 s |
| 42 | 0.1 s | 7.5 s | shadow geometry validation (1.4 s) | 8.2 s |
| 777 | 4.0 s | 7.2 s | shadow geometry validation (1.3 s) | 11.6–12.6 s |

Pipeline stages take about the same time for every seed. The difference is in generation: when a scenario cannot be placed (for example, every eligible street already has resurfacing), the generator retries until its attempt limit before giving up. With seed 777 that costs about 4 seconds. It does not affect the outputs, only the runtime.

## Screenshots

The images in `docs/img/demo/` were captured from the dashboard running on the synthetic workspace. To regenerate them:

```bash
python -m pip install -r demo/requirements-docs.txt
python demo/plot_city.py demo/workspace docs/img/demo/00-cidade-sintetica.png
python -m streamlit run demo/workspace/dashboard/app.py --server.headless true &
python demo/capture_screenshots.py --output docs/img/demo
```

The map page needs internet access for basemap tiles, so the static figure `00-cidade-sintetica.png` shows the network instead. The protection page uses the current date as reference, so its counts change over time; the generator's reference date is fixed.

## Limitations

- A regular grid is easier than a real city. There are no diagonals, roundabouts, multi-carriageway avenues, renamed streets or numbering anomalies.
- The scenario mix is designed, not sampled from reality. High percentages show that the code behaves as specified in these cases; they are not estimates of real-world accuracy.
- Notification positions follow a uniform distribution along blocks.
- The ground truth assumes that resurfacing records do not overlap on the same block.
- The number of records per scenario is a target; saturating scenarios (full extent, to end of street, homonym) may end up with fewer records, depending on the seed.
- The protection page uses the current date, while the generator uses a fixed reference date; protection counts in the dashboard therefore drift over time.
