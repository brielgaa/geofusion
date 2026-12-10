# Local data boundary

The directories below are local operational inputs or generated artifacts and
are intentionally excluded from the public release:

- `data/raw/` — source workbooks, notification exports and other operational inputs;
- `data/processed/` — normalized records, geometry evidence, reports, logs and review artifacts;
- `data/cache/` — road-network caches, downloaded images and generated indexes.

Do not commit, upload or redistribute these directories without explicit data
ownership and publication approval. The operational SQLite lookup index is also
local-only; rebuild it locally from approved inputs when needed.

For a public, reproducible run without operational data, use the synthetic
demo dataset described in [docs/synthetic-demo.md](../docs/synthetic-demo.md).
It runs in the disposable `demo/workspace/` and never reads or writes this
directory.

## Expected counts for the private-data tests

The test `tests/test_operational_dashboard.py::test_operational_context_uses_real_artifacts`
(marker `private_data`) checks the local operational artifacts against expected
counts. Those counts are not versioned; they are read from a local file:

```text
data/processed/private_test_expectations.json
```

`data/processed/` is ignored by Git, so the file stays on the machine that holds
the operational data. To create it:

1. Run the official pipeline on the approved local inputs (`python src/transform.py`).
2. Confirm the counts you expect for this dataset version: the number of
   resurfacing records loaded by the dashboard and how many of them have the
   `OFFICIAL` quality tier.
3. Write them to the file, using exactly these two keys:

   ```json
   {
     "recapes": 1000,
     "official_geometries": 400
   }
   ```

   The values above are **fictitious placeholders**; replace them with the
   counts of your local dataset. Do not copy real counts into any tracked file,
   issue, pull request or log.
4. Run the full suite: `python -m pytest -q`.

If the file is missing, the test fails with a message pointing to this path
instead of being skipped, so a missing expectation cannot pass unnoticed. When
the operational inputs are refreshed and the counts change legitimately, update
the file after reviewing the new pipeline output. Check that it is not tracked
with `git status --ignored data/processed/`.
