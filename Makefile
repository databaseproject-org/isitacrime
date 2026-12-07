# Run checks and build targets for the federal databases. Supply source paths to export or assemble data.
SHELL := /bin/bash
.DEFAULT_GOAL := help
PYTHON ?= python3
RC_ROOT ?= $(CURDIR)
OUT ?= $(RC_ROOT)/downloads
DOWNLOADS ?= $(OUT)
export RC_ROOT
TMPDIR ?= $(RC_ROOT)/scratch
export TMPDIR
export PYTHONPATH := $(CURDIR)
export PYTHONDONTWRITEBYTECODE := 1
export LIVE_OK := 0

.PHONY: help guard test-unit test-quick export validate-export standards-check source-standards
help:
	@echo 'guard: check answer-key isolation; test-unit: run unit tests; export: build the public DuckDB downloads'
guard:
	$(PYTHON) -m us.tests.scoring.guard
test-unit:
	@mkdir -p "$(TMPDIR)"
	$(PYTHON) -m us.tests.unit.run
test-quick: guard test-unit
export:
	@test -n "$(INPUTS)" -a -n "$(REACH_EVIDENCE)" || (echo 'Set INPUTS to the snapshot folder and REACH_EVIDENCE to the approved evidence file'; exit 2)
	$(PYTHON) -m us.build.export_database --inputs "$(INPUTS)" --out "$(OUT)" --public-reach-bases "$(REACH_EVIDENCE)" $(if $(METADATA),--metadata-dir "$(METADATA)",) $(if $(PREVIOUS_ENFORCEMENT),--previous-enforcement "$(PREVIOUS_ENFORCEMENT)",)
validate-export:
	$(PYTHON) -m us.build.validate_export --export "$(DOWNLOADS)" $(if $(METADATA),--metadata-dir "$(METADATA)",)
source-standards:
	@test -n "$(INPUTS)" -a -n "$(STANDARDS_OUT)" || (echo 'Set INPUTS to snapshots and STANDARDS_OUT to a review folder'; exit 2)
	$(PYTHON) -m us.build.standards_check --db "rules=$(INPUTS)/federal_rules.duckdb" --db "reference=$(INPUTS)/federal_reference.duckdb" --db "enforcement=$(INPUTS)/federal_enforcement.duckdb" --root "$(CURDIR)" --out "$(STANDARDS_OUT)"
standards-check: validate-export
	$(PYTHON) -m us.build.check_names --export "$(DOWNLOADS)"

.PHONY: download-guide assemble fingerprints pipeline test-downloads
test-downloads:
	@mkdir -p "$(TMPDIR)"
	$(PYTHON) -m us.build.audit_downloads --downloads "$(DOWNLOADS)" --work "$(TMPDIR)" --shared-exceptions "$(CURDIR)/us/build/shared_wording_fingerprints.tsv" $(if $(strip $(PARTY_CHECKS)$(RECORD_EVIDENCE)$(NATIVE_IDS)$(INPUTS)),--party-checks "$(PARTY_CHECKS)" --record-evidence "$(RECORD_EVIDENCE)" --native-ids "$(NATIVE_IDS)" --source-snapshots "$(INPUTS)",)
download-guide:
	$(PYTHON) -m us.build.download_guide --downloads "$(DOWNLOADS)"
assemble:
	@test -n "$(STAGING)" -a -n "$(RULES_OUT)" -a -n "$(REFERENCE_OUT)" || (echo 'Set STAGING, RULES_OUT and REFERENCE_OUT for a local build'; exit 2)
	$(PYTHON) -m us.build.build --staging "$(STAGING)" --db "$(RULES_OUT)" --reference-db "$(REFERENCE_OUT)"
pipeline:
	$(PYTHON) -m us.sources.incremental.run --dry-run
include us/sources/incremental/pipeline.mk
