# PRTS catalog candidate ETL

This fork-local pipeline fetches PRTS reference pages and builds an immutable candidate bundle under `tools/data-etl/candidates/`. It never writes the application's `data/*.json`; use the separate `scripts/prts-catalog-review.py` to compare a candidate `release.json` with those catalogs.

## Install and run

Requires Python 3.11+, Node.js 22+, and a browser. Install Python dependencies in a virtual environment: `python3 -m venv .venv && . .venv/bin/activate && python -m pip install -e tools/data-etl`. Install browser tooling with `npm install --prefix tools/data-etl --no-save playwright` and `npm exec --prefix tools/data-etl -- playwright install chromium` (Linux CI may also need `npm exec --prefix tools/data-etl -- playwright install-deps chromium`).

After this one-time setup, run the complete local update from the repository root:

```sh
python3 scripts/update-prts-reference.py
```

The command first checks the nine PRTS page revisions. If unchanged, it stops without opening a browser. If changed, it captures the pages, builds an isolated candidate, compares it with the reviewed baseline, writes `tools/data-etl/candidates/review-summary.md`, and updates the display-only `data/prts_operator_reference.json` when the formal operator page changes. It advances the revision checkpoint only when the capture matches the checked revisions. Run `python3 scripts/update-prts-reference.py --force` to recheck all pages, or `--from-review` to rebuild from a saved capture without browser access. New recognition and decision rules still require maintainer validation and publication.

The review summary compares cross-page membership conflicts with `tools/data-etl/known-disagreements.json`. Unchanged conflicts are counted briefly; new, changed, or resolved conflicts are listed for attention. This file is a record of previously seen discrepancies, not an approval list: any remaining conflict still blocks calculated-rule activation. Update the snapshot only after a maintainer has checked the complete PRTS candidate and source revisions.

```sh
node tools/data-etl/scripts/fetch_prts_browser.mjs
PYTHONPATH=tools/data-etl/src python3 -m data_etl --from-review
```

Or fetch and generate the candidate in one command:

```sh
PYTHONPATH=tools/data-etl/src python3 -m data_etl --update
```

Candidates remain separate and are never activated into application runtime data. Review using `python3 scripts/prts-catalog-review.py tools/data-etl/candidates/releases/<releaseId>/release.json --output tools/data-etl/candidates/catalog-review.json`.

To check which installed operator memberships affect calculation, run `python3 scripts/review-prts-runtime-membership.py --candidate tools/data-etl/candidates/releases/<releaseId>/release.json --out tools/data-etl/candidates/runtime-membership-review`. Read `REVIEW.md` first; `membership.json` contains the full unmatched roster. The command checks both PRTS operator and covenant pages, but never edits `data/operators.json` or enables rules. The installed roster has no game IDs, so the report uses unique names and explicitly lists unmatched entries for manual review.

When upstream has updated its operator and strategy tables, stage only the fields that match the captured PRTS candidate. From this fork, run `git fetch origin main --filter=blob:none` and then `python3 scripts/sync-reviewed-prts-runtime.py --release tools/data-etl/candidates/releases/<releaseId>`. The command reads upstream's local Git ref, checks PRTS operator/covenant membership, tiers and both trait texts, confirms changed strategy descriptions and HP against the strategy page, and writes `operators.json`, `strategies.json`, `codex_extra.json`, UI mock `catalog.json`, plus `review.json` under `out/prts-runtime-staged/`. Existing display-only newcomers stay out of game recognition on repeated runs. A maintainer reviews that report before copying the staged tables into `data/` and `src/ui/src/lib/mock/`; this command does not publish a package or approve economy, probability, enemy-wave or combat-effect assumptions. If the source formats change, the command stops for manual review.

The private scheduled updater is separate from this desktop source snapshot. It stages a validated display catalog for the maintainer without serving player traffic. The app checks the GitHub-hosted catalog when the PRTS tab opens and falls back to its bundled copy offline. GitHub Releases or Mirror酱 distribute app packages. Neither path activates new recognition, combat profiles, or calculation rules.

For an offline rebuild, place a complete review bundle (`manifest.json`, `extracts.json`, `comparison.json`, source HTML/text files described by its manifest) in `tools/data-etl/review/`, then run `PYTHONPATH=tools/data-etl/src python3 -m data_etl --from-review`.
