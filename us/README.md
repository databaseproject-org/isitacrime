<picture><source media="(prefers-color-scheme: dark)" srcset="../docs/images/wordmark-dark.png"><img src="../docs/images/wordmark-light.png" width="292" alt="IS IT A CRIME?"></picture>

# United States

The three federal databases cover the U.S. Code, federal regulations, rules for federal land and how the government enforces them. Each download identifies its sources and gives the date of the data snapshot.

## Downloads

<!-- download-links -->
### Rules

Statutes, regulations, prohibited acts and their penalty links. [Rules table guide](schema/federal_rules/README.md)

- [Rules database](https://github.com/databaseproject-org/isitacrime/releases/download/v1.2/federal_rules.duckdb.zst) (355,949,885 bytes)
  SHA-256 `41e9bcbbf72531a3fa009cf7d8d821179584014b364223f1717f0418045597ed`

### Reference

Agencies and places, with federal land restrictions and dated summaries of federal designation lists. [Reference table descriptions](schema/federal_reference/README.md)

- [Reference database](https://github.com/databaseproject-org/isitacrime/releases/download/v1.2/federal_reference.duckdb.zst) (9,008,255 bytes)
  SHA-256 `1c4ee22e8d8eb6d44dc476b9841f283bf498c76d4b5536a34d430bfb0fe62d35`

### Enforcement

Court cases and charges, with citations for published and unpublished opinions, plus agency actions. [Enforcement schema](schema/federal_enforcement/README.md)

- [Enforcement database](https://github.com/databaseproject-org/isitacrime/releases/download/v1.2/federal_enforcement.duckdb.zst) (681,419,772 bytes)
  SHA-256 `734ba6e33e7f24b3b03229e5e22319a796def62652fdb8d10dcef6d7c303d218`

The [checksum list](https://github.com/databaseproject-org/isitacrime/releases/download/v1.2/SHA256SUMS) covers the three database downloads. Verify the hashes from the download folder with `sha256sum -c SHA256SUMS`. On macOS, use `shasum -a 256 -c SHA256SUMS`. On Windows, run `certutil -hashfile <file> SHA256` for each archive and compare it with the checksum list.

Unpack the verified archives in Bash. On Windows, use Git Bash or Windows Subsystem for Linux (WSL).

```sh
zstd -d federal_rules.duckdb.zst &&
zstd -d federal_reference.duckdb.zst &&
zstd -d federal_enforcement.duckdb.zst
```

<!-- end-download-links -->

[Earlier downloads (v1.1)](https://github.com/databaseproject-org/isitacrime/releases/tag/v1.1) · [v1](https://github.com/databaseproject-org/isitacrime/releases/tag/v1)

[Worked queries](WORKED_QUERIES.md) show how to look up particular rules, readings and enforcement records.

The [campfire walkthrough](../docs/campfire.md) starts with a regulation and traces its penalties. The [method](../docs/DESIGN.md) explains which records we include and why we withhold enforcement subjects' names.

Some federal cases charge a state law that federal law adopts (for example, traffic law in national parks), and those charges keep the state statute ID, which doesn't resolve in the federal rules database.

## SNAP retailer decisions

The Food and Nutrition Service supplied the SNAP retailer decisions. The agency supplied 3,105 spreadsheet rows. We merged two rows into their matching decisions. One retained both conflicting outcomes. The other had a different spelling at the same address. We held out two rows with the same case number and different decisions while we wait for the agency to clarify them. That leaves 3,101 decisions.

The agency dated 3,100 decisions from January 8, 2021 to January 31, 2024. There were 1,744 disqualification cases, 183 penalty cases and 1,174 eligibility cases. Each entry keeps the agency’s case number and case type. On review, the agency sustained 2,701 actions, reversed 343 and modified 54. The source leaves three outcomes unresolved. Two are blank and one has conflicting outcomes. The sanction count includes 1,545 sustained disqualifications and 136 sustained penalties. The agency’s list leaves the resulting action unspecified for the 54 modifications.

The source is the agency’s response to a Freedom of Information Act request. The records cover final decisions on review. General legal authority is given by case type. [Source terms](../docs/SOURCES.md#food-and-nutrition-service-retailer-decisions) · [Enforcement schema](schema/federal_enforcement/SCHEMA.md#snap_decision_outcomes)

## Quick start

For the download and test steps, install Zstandard, DuckDB, and `make`.

Install [the DuckDB command-line tool](https://duckdb.org/install/) to run the SQL, or install the pinned Python package with `python -m pip install duckdb==1.5.6`. The [Python walkthrough](../docs/campfire.md#run-the-same-queries-in-python) runs the same steps.

From the repository root, use Python 3.12 to create the environment and install the test dependencies before running the unit tests. If you use Windows Python in Git Bash, run `python -m venv .venv` to create the environment and `. .venv/Scripts/activate` to activate it. Tests that need the original rules, reference or enforcement build databases, staging files or agency inputs skip when those inputs are absent. The citation-resolution and enforcement-loader tests also skip without the original enforcement loaders.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
make test-unit
```

Use `make download-guide DOWNLOADS=/path/to/downloads` from the repository root to refresh the links, sizes and checksums on this page. Point it at a folder containing only the four release attachments.
