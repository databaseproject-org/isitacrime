# <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/wordmark-dark.png"><img src="docs/images/wordmark-light.png" width="292" alt="IS IT A CRIME?"></picture>

*A guide to federal crimes in statutes, regulations and rules for federal land.*

Is It a Crime? is a Database Project publication. The data connects federal rules to their penalties, shows how we count prohibited acts, and links enforcement records to the laws agencies and courts use. For the project and its public overview, visit [Database Project](https://databaseproject.org) and [Is It a Crime?](https://isitacrime.org).

## Use restrictions

CourtListener's terms prohibit using its data for consumer reports and eligibility decisions covered by the Fair Credit Reporting Act. [CourtListener terms](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies)

## What this is

The release covers U.S. federal law and enforcement. It includes statutes, regulations and rules for federal land, a directory of agencies and places, and records of charges and agency actions.

We focus on government conduct and policy, so we withhold the names of people and companies charged or named as respondents in enforcement records. We keep the names of agencies, courts and places, along with names printed in laws. Opinion citations keep the government side, any reporter citation, the court and year. Court opinions omit private parties’ names in captions and quoted text. Cases keep their court and docket number. Opinions have a publisher lookup and give the court and docket when available.

## Why it exists

We wanted to see what conduct can carry a federal criminal penalty and how the government uses those laws. To decide whether to count a regulation, we follow the authority from the rule to the statute that supplies the penalty and check whether that penalty reaches the conduct.

AI made this first known tally of federal crimes possible. The code and data are here so you can check the work and adapt the approach.

## How it works

We start with official legal text and build maps of statutes, regulations, agencies and places. Models read the rules for prohibitions and penalties. Scripts connect those readings and use enforcement records to check the links. The counts are estimates made by software. Please check the official text if a rule may apply to you.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/federal-count-dark.png">
  <img src="docs/images/federal-count-light.png" alt="The first known tally. 8,866 criminal acts in the U.S. Code and 372,423 in the CFR, for a total of 381,289. About 1,403 federal land entries cover conduct absent from the CFR.">
</picture>

About 1,403 entries in rules posted on federal land cover conduct the CFR doesn't. [How we count](docs/DESIGN.md#each-rule-had-to-pass-three-tests)

We made 351 comparisons with agencies' published annual totals. The summary uses 146 comparisons selected for comparable measures. The median was 100% of the published total, and 99 were between 90% and 110%. Across the datasets and years reviewed on December 4, 2026, we held records for 1,378, found none for 263 within the collection windows, and counted 153 outside those windows. [Coverage records and queries](us/coverage/README.md)

## Try the campfire example

Follow the [campfire walkthrough](docs/campfire.md) to query 36 CFR 2.13 and trace the penalties to the U.S. Code. The [federal download guide](us/README.md) has the table guides and instructions. The [v1.2 release](https://github.com/databaseproject-org/isitacrime/releases/tag/v1.2) has the databases and checksums.

For the download and test steps, install Zstandard, DuckDB, and `make`. The checksum command uses `sha256sum`. On macOS, use `shasum -a 256 -c SHA256SUMS`. On Windows, run `certutil -hashfile <file> SHA256` for each archive and compare the result with the checksum list. After checking the hashes, run the commands below in Bash. On Windows, use Git Bash or Windows Subsystem for Linux (WSL).

Install [the DuckDB command-line tool](https://duckdb.org/install/) to run the SQL, or install the pinned Python package with `python -m pip install duckdb==1.5.6`. The [Python walkthrough](docs/campfire.md#run-the-same-queries-in-python) runs the same steps.

From the repository root, use Python 3.12 to create the environment and install the test dependencies before running the unit tests. If you use Windows Python in Git Bash, run `python -m venv .venv` to create the environment and `. .venv/Scripts/activate` to activate it. Tests that need the original rules, reference or enforcement databases or source inputs skip when those inputs are absent. The citation-resolution and enforcement-loader tests also skip without the original enforcement loaders.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
make test-unit
```

| Goal | Command or guide |
| --- | --- |
| Check that the accuracy test stays separate | `make guard` |
| Review what the models read | [Prompts and grading](us/reads/README.md) |
| See the settled accuracy test | [Answer keys](us/answer_keys/README.md) |
| Build downloads from the unpublished snapshots | [Rebuild guide](docs/INGEST.md) |
| Refresh the download guide from a folder containing only the four release attachments | `make download-guide DOWNLOADS=/path/to/downloads` |

## Tree at a glance

```text
docs/         Method, sources and walkthrough
us/
  schema/     Table and field guides
  sources/    Federal source collection and parsing
  build/      Database assembly and export
  reads/      Prompts, pack builders and grading
  answer_keys/ Published accuracy checks
  tests/      Software checks
```

## Conventions

A CFR item marks a prohibition at its place in the text. A U.S. Code item follows a penalty offense where one is recorded. An item can contain several acts, and a section can contain several items. We count civil penalties separately from crimes. The largest penalty shown can depend on intent, a repeat offense or another condition.

Downloadable data comes with checksums and a description of each file. Alex Rienzie holds the rights in the original contributions. The code uses Apache 2.0 and the compilation uses CC BY 4.0. Source material keeps its own terms. [Code license](LICENSE) · [Data license](LICENSE-DATA) · [Notice](NOTICE)

## Where to read next

| For | Read |
| --- | --- |
| Inputs and reproducibility | [Rebuild guide](docs/INGEST.md) |
| Tables and links between records | [Schema](docs/SCHEMA.md) |
| Publishers, dates and reuse | [Sources](docs/SOURCES.md) |
| How we count | [Method](docs/DESIGN.md) |
| Coverage and gaps | [Known limitations](docs/GAPS.md) |
| Release history | [Changelog](CHANGELOG.md) |
| How to suggest a correction | [Contributing](docs/CONTRIBUTING.md) |

Built by [Alex Rienzie](https://alexrienzie.com/) · Design by Kara Hobby
