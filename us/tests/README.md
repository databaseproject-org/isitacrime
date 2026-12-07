# Tests

*Publication, frozen-test isolation and portable unit checks.*

## What this is

These checks cover release requirements, separation of the answer key and the portable database utilities. Tests that need additional source records run when you supply authorized copies.

## Why this is separate

The guard checks that the answer key stays separate from build inputs. The unit tests exercise the software on specific examples.

## How this works

Run the checks from the repository root. The walkthrough shows how to query the released databases.

## How to run things

Run reference commands from the repository root with an isolated working root.

| Goal | Command or guide |
| --- | --- |
| Run the unit checks | `make test-unit` |
| Understand full-build inputs | [Ingest guide](../../docs/INGEST.md) |
| Read the release boundary | [Known limitations](../../docs/GAPS.md) |

## Tree at a glance

```text
unit/         Portable utilities and data-dependent tests
scoring/      Evaluation and frozen-test isolation
```

## Conventions

Keep the current answer key outside the checkout and any build inputs until its build ships.

## Where to read next

| Need | Guide |
| --- | --- |
| Overall data flow | [Overview](../../README.md) |
| Source restrictions | [Sources](../../docs/SOURCES.md) |
| Table definitions | [Schema](../../docs/SCHEMA.md) |
