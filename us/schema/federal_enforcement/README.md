# Federal cases and enforcement

*The public tables and the records they describe.*

## What this is

The schema describes what each row represents and where the records came from.

## How it works

We check reuse terms and withhold fields that can identify private parties. Each data description says how the records were made.

## How to use it

Read the schema and source restrictions before joining or counting records. Use the released facts for totals of the public subset.

| Goal | Guide |
| --- | --- |
| Understand fields and row counts | [Schema](SCHEMA.md) |
| Review reuse conditions | [Sources](../../../docs/SOURCES.md) |

## Conventions

Use identifiers to link the records. The schema shows which fields we withheld.

A link marked Collection opens the agency's site or a group of records. Use the publisher's record number or docket to locate an action when one is supplied. Railroad actions record the report address and PDF page separately. CourtListener opinion numbers lead to records without including the opinion title in the address.

Opinions keep the government side of the caption, the reporter citation, court and year. Private parties’ names are withheld from captions, citations, quotations and supporting evidence. Unpublished opinions give the court and docket where recorded and a neutral publisher address. The opinion links distinguish a citation near charging language from a holding identified in the opinion.

Query `agency_actions` and `charges` to follow enforcement records. Actions and documents use the source’s identifier where it can be shared. A neutral key takes the place of an identifier that contains a private name. The separate source locator keeps the publisher’s record number where available.

SNAP retailer decisions use the agency’s case number and decision date. [Decision outcomes](SCHEMA.md#snap_decision_outcomes) record what the agency reported. [Enforcement tiers](SCHEMA.md#tiered_agency_actions) count sustained disqualifications and penalties as sanctions. The tiers show reversed, modified and unresolved decisions separately. [General legal authority](SCHEMA.md#snap_case_type_provisions) links case types to the law that governs them.
