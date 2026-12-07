#!/bin/bash
# Read agency and rules inputs and write the agency assignments and totals.
set -e
cd "$(dirname "$0")/../../.."
export RC_ROOT=${RC_ROOT:-$PWD}
: "${RC_BASE_STAGING:?Set RC_BASE_STAGING to a staging copy}"
export RC_STEP_WORK=${RC_STEP_WORK:-$RC_ROOT/scratch/agencies}
export RC_STAGING=$RC_STEP_WORK/staging RC_STORE=$RC_STEP_WORK/assembled RC_RULES_DB=$RC_STEP_WORK/federal_rules.duckdb
export TMPDIR=${TMPDIR:-$RC_ROOT/scratch}
export PYTHONPATH=.
PY=${PYTHON:-python3}
LOG=$RC_STEP_WORK/reports
mkdir -p "$LOG" "$TMPDIR"
rm -rf "$RC_STEP_WORK/staging"
cp -a "$RC_BASE_STAGING" "$RC_STEP_WORK/staging"
for s in agencies agency_figures; do echo "== $s $(date +%T)"; $PY -m us.build.steps.$s > $LOG/$s.log 2>&1 || { tail -20 $LOG/$s.log; exit 1; }; done
echo "== build $(date +%T)"; $PY -m us.build.build > $LOG/build.log 2>&1
echo "== done $(date +%T)"
