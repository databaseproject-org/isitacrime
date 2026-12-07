# Database assembly

*Assembly, calculations and integrity checks for the federal data.*

## What this is

The loaders combine legal text, source records and model readings into working databases. Calculation steps derive the relationships and counts used by the public release.

## Why this is separate

The separation between inputs and calculations lets a correction be rebuilt through the same sequence that produced the result. The export starts from a verified snapshot. A complete build from original sources also needs the inputs listed in the ingest guide.

## How this works

Load source inputs, assemble the legal and reference structure, derive counts, then run integrity and publication checks. The loader and calculation modules are called in their build order.

## How to run things

Run reference commands from the repository root with an isolated working root.

| Goal | Command or guide |
| --- | --- |
| Query the release | [Campfire walkthrough](../../docs/campfire.md) |
| Understand full-build inputs | [Ingest guide](../../docs/INGEST.md) |
| Read the release boundary | [Known limitations](../../docs/GAPS.md) |

## Tree at a glance

```text
loaders/  Modules that load source inputs
steps/    Calculations called during assembly
*.py      Assembly and integrity helpers
```

## Conventions

Official records and model readings are inputs. Counts, relationships and release files are derived. Use an isolated working root and explicitly supplied database copies.

## Where to read next

| Need | Guide |
| --- | --- |
| Overall data flow | [Overview](../../README.md) |
| Source restrictions | [Sources](../../docs/SOURCES.md) |
| Table definitions | [Schema](../../docs/SCHEMA.md) |
