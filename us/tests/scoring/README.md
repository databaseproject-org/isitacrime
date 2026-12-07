# Scoring and test isolation

*These modules enforce separation between frozen evaluation material and build inputs.*

## What this holds

These modules keep frozen evaluation material separate from build inputs.

## How this works

From the repository root, run `make guard`.

## Conventions

Use an isolated working root. Source inputs and derived outputs stay separate.

## Where to read next

See the repository overview for the data flow, the ingest guide for full-build inputs and the known-limitations guide for what this release leaves out.
