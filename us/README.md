<picture><source media="(prefers-color-scheme: dark)" srcset="../docs/images/wordmark-dark.png"><img src="../docs/images/wordmark-light.png" width="292" alt="IS IT A CRIME?"></picture>

# United States

The three federal databases cover the U.S. Code, federal regulations, rules for federal land and how the government enforces them. Each download identifies its sources and gives its publication date.

## Downloads

<!-- download-links -->
### Rules

Statutes, regulations, prohibited acts and their penalty links. [Rules table guide](schema/federal_rules/README.md)

- [Rules database](https://github.com/databaseproject-org/isitacrime/releases/download/v1/federal_rules.duckdb.zst) (358,603,939 bytes)
  SHA-256 `042b2a797051137e242f7190234015e16fd821f7da9060abf5a64d712f02830a`

### Reference

Agencies and places, with federal land restrictions and dated summaries of federal designation lists. [Reference table descriptions](schema/federal_reference/README.md)

- [Reference database](https://github.com/databaseproject-org/isitacrime/releases/download/v1/federal_reference.duckdb.zst) (9,026,048 bytes)
  SHA-256 `9fa72f6632dc52614b167812027f95e0dc5e3a4649fafdd6cde997cf4ea660cf`

### Enforcement

Court cases and charges, with citations for published and unpublished opinions, plus agency actions. [Enforcement schema](schema/federal_enforcement/README.md)

- [Enforcement database](https://github.com/databaseproject-org/isitacrime/releases/download/v1/federal_enforcement.duckdb.zst) (684,038,818 bytes)
  SHA-256 `feb1613d6fdef1c0f4e0f2f5b60a67d9d8b72012e09f088c8cdf6017cca6b62b`

The [checksum list](https://github.com/databaseproject-org/isitacrime/releases/download/v1/SHA256SUMS) covers the three database downloads. Verify the hashes from the download folder with `sha256sum -c SHA256SUMS`. On macOS, use `shasum -a 256 -c SHA256SUMS`. On Windows, run `certutil -hashfile <file> SHA256` for each archive and compare it with the checksum list.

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
