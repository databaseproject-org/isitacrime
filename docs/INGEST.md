# Build the downloads from a snapshot

The exporter requires the three original federal DuckDB snapshots and the checksum list issued with those snapshots. Those inputs and the approved descriptions of why each penalty reaches a rule are unpublished. The approved descriptions come in a CSV that pairs the SHA-256 of each original description with its approved text. Use the column names `original_digest` and `public_text`. The exporter opens the originals read-only and applies the source reuse and privacy rules to write three compressed downloads. If you have the release, start with the [download and verification guide](../us/README.md) and the [query walkthrough](campfire.md).

The enforcement export also uses the warning letter listing row numbers and the recorded readings of private-party names. Supply these with the original snapshots. The readings identify the source record and original wording and give the start and end of each name to withhold. Changes to source wording need a fresh decision. Supply the reviewed opinion spans as `opinion_caption_name_spans.tsv` with the snapshot. The fields are `document_id`, `value_sha256`, `start` and `end`. The same offsets apply wherever the exact caption is printed. Supply `caption-no-private-party.tsv` for captions approved to appear as printed. Use the column headers `document_id`, `caption_sha256` and `reason`.

Supply the record identifier crosswalk as `record_identifiers.tsv` beside the original snapshots. It has `kind`, `original` and `public` columns. Keep it with the private inputs so the next export can reuse the same identifiers. The download audit verifies the archive checksums, screens identifiers and checks shared wording against the [approved public fingerprints](../us/build/shared_wording_fingerprints.tsv). It also reports eight-character text digests used in CFR paragraph identifiers.

Run either command from the repository root.

```sh
make test-downloads DOWNLOADS=downloads
python3 -m us.build.audit_downloads --downloads downloads --work scratch --shared-exceptions us/build/shared_wording_fingerprints.tsv
```

For a comparison with the original records, also supply the frozen snapshots through `INPUTS` and the reviewed evidence through `PARTY_CHECKS`, `RECORD_EVIDENCE` and `NATIVE_IDS` when running `make test-downloads`. That comparison verifies party names and short forms against the recorded parties or independently reviewed name spans. It traces identifiers that resemble digests to their source records.

For snapshots with older reading identifiers, supply the identifier translation with the original inputs as `source_read_ids.json`. The JSON object pairs the SHA-256 of each original identifier with its public identifier.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
make export INPUTS=/path/to/snapshot REACH_EVIDENCE=/path/to/reach_evidence.csv OUT=/path/to/downloads
make standards-check DOWNLOADS=/path/to/downloads
```

Install `zstd` for compression and decompression. Building the downloads needs room for fresh database files and at least 8 GB of free space beyond the build estimate.

To keep the previous release’s enforcement action numbers, set `PREVIOUS_ENFORCEMENT` to the path of its unpacked enforcement database.

Follow the [campfire walkthrough](campfire.md) to check and query the release. See [record identifiers and joins](SCHEMA.md) and [source terms](SOURCES.md).

## Rebuilding from original sources

The adapters take historical inputs from paths you supply. The [enforcement input manifest](../us/build/loaders/enforcement/input_manifest.tsv) lists them by loader. They show how we parsed official records, built maps of laws and agencies, and assembled the databases. A full source rebuild also needs the original collection and model readings. Older build scripts and their tests refer to Parquet for historical inputs. To query the public data, unpack the three DuckDB downloads and use the command-line or Python steps in the [campfire walkthrough](campfire.md). To rebuild the public downloads, use the DuckDB snapshot command above.

The historical confidence calculation needs the earlier CFR table named by `RC_HISTORICAL_MAIN_TABLE`. Rebuilding the saved model cache also needs the original reading files. Set `RC_COLD_STAGE` to a JSON file that lists the inputs. List the classification instructions in `classification_instructions`. For each entry in `regulation_reads`, give the `task`, `model`, `instruction_files` and `result_files`. Map each place reader to its instruction files in `place_instructions`. The file listed in `place_entries` holds a list of entries with `id`, `text` and `readers`. Each `readers` object maps a reader to its act identifiers. Paths can be relative to the input list.

The historical validation scorer uses the original samples, answer files and snapshot. Set `RC_SCORING_INPUTS` to their parent folder with `main/`, `count/`, `snapshot/` and `work/` subfolders. Older development samples can go in `development/` within that folder. The published recall replay uses the answer key bundled with the release.

For the historical file loaders, use `RC_FJC_DEFENDANTS` for the Federal Judicial Center defendant extract, `RC_COMPENDIA_DIR` for the park compendium and unit tables, and `RC_COMPENDIA_RESTATEMENTS` for the park compendium restatement table. To protect additional input folders from fetch writes, list them in `RC_FROZEN_INPUTS` using the system path separator.
