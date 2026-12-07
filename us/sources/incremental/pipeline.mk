# Read federal source files and write fingerprints used to identify changes.
PY ?= $(PYTHON)
fingerprints:
	PYTHONPATH=. $(PY) -m us.sources.incremental.fingerprints
.PHONY: fingerprints
