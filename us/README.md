<picture><source media="(prefers-color-scheme: dark)" srcset="../docs/images/wordmark-dark.png"><img src="../docs/images/wordmark-light.png" width="292" alt="IS IT A CRIME?"></picture>

# United States

The three federal databases cover the U.S. Code, federal regulations, rules for federal land and how the government enforces them. Each download identifies its sources and gives the date of the data snapshot.

## Downloads

<!-- download-links -->
### Rules

Statutes, regulations, prohibited acts and their penalty links. [Rules table guide](schema/federal_rules/README.md)

- [Rules database](https://github.com/databaseproject-org/isitacrime/releases/latest/download/federal_rules.duckdb.zst) (356,434,419 bytes)
  SHA-256 `062b0f811ca025e62ffec27fed103e20e06843c28c08a0b8866b3092d46ae1bb`

### Reference

Agencies and places, with federal land restrictions and dated summaries of federal designation lists. [Reference table descriptions](schema/federal_reference/README.md)

- [Reference database](https://github.com/databaseproject-org/isitacrime/releases/latest/download/federal_reference.duckdb.zst) (8,950,188 bytes)
  SHA-256 `68713e348f59b36d808146e2bd2e9615239045f52ab14fc81148a8c104ff0e49`

### Enforcement

Court cases and charges, with citations for published and unpublished opinions, plus agency actions. [Enforcement schema](schema/federal_enforcement/README.md)

- [Enforcement database](https://github.com/databaseproject-org/isitacrime/releases/latest/download/federal_enforcement.duckdb.zst) (679,906,016 bytes)
  SHA-256 `5d17f33cc4076eab47864a5c0678a76e01749cd2215053cd036f98244e4ae7be`

The [checksum list](https://github.com/databaseproject-org/isitacrime/releases/latest/download/SHA256SUMS) covers the three database downloads. Verify the hashes from the download folder with `sha256sum -c SHA256SUMS`. On macOS, use `shasum -a 256 -c SHA256SUMS`. On Windows, run `certutil -hashfile <file> SHA256` for each archive and compare it with the checksum list.

Unpack the verified archives in Bash. On Windows, use Git Bash or Windows Subsystem for Linux (WSL).

```sh
zstd -d federal_rules.duckdb.zst &&
zstd -d federal_reference.duckdb.zst &&
zstd -d federal_enforcement.duckdb.zst
```

<!-- end-download-links -->

[Worked queries](WORKED_QUERIES.md) show how to look up particular rules, readings and enforcement records.

The [campfire walkthrough](../docs/campfire.md) starts with a regulation and traces its penalties. The [method](../docs/DESIGN.md) explains which records we include and why we withhold enforcement subjects' names.

Some federal cases charge a state law that federal law adopts (for example, traffic law in national parks), and those charges keep the state statute ID, which doesn't resolve in the federal rules database.

## SNAP retailer decisions

The enforcement download now includes 3,101 final decisions from the Food and Nutrition Service. The dated decisions run from January 8, 2021 to January 31, 2024. They include 1,744 disqualification cases, 183 penalty cases and 1,174 eligibility cases. Each entry keeps the agency’s case number and case type. The outcome is recorded separately, including one decision with conflicting outcomes and two with no reported outcome.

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
