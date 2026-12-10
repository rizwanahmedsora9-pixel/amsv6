#!/usr/bin/env bash
# check_docs.sh — lightweight living-doc check for sdlc-software-development-loop-cycle/
# Verifies: required files exist, YAML header fields present, last_updated sane,
# relative markdown links resolve, Change History (append-only) table present.
# Exit 0 = pass, 1 = failures.  Usage: bash scripts/check_docs.sh
set -u
cd "$(dirname "$0")/.." || exit 1
FAIL=0
err() { echo "FAIL: $*"; FAIL=1; }

REQUIRED=(
  README.md 00_PROGRESS_LEDGER.md 01_PRD.md 02_BRD_AND_BUSINESS_RULES.md
  03_USER_PERSONAS_AND_JOURNEYS.md 04_FEATURE_CATALOG.md 05_SRS_FUNCTIONAL_AND_NFR.md
  06_SYSTEM_ARCHITECTURE.md 07_TECHNICAL_DESIGN.md 08_DATA_MODEL_AND_DB.md
  09_API_AND_INTERFACE_SPEC.md 10_UI_UX_DESIGN_SYSTEM.md 11_TECH_STACK_AND_DEPENDENCIES.md
  12_CONFIG_ENV_AND_SECRETS_MAP.md 13_SECURITY_AND_PRIVACY.md 14_TEST_STRATEGY_AND_QA.md
  15_DEVOPS_CICD_DEPLOYMENT.md 16_OBSERVABILITY_AND_OPERATIONS.md
  17_DEVELOPER_ONBOARDING.md 18_CODING_STANDARDS_AND_PATTERNS.md
  19_AI_VIBE_CODING_GUIDE.md 20_PROMPT_LIBRARY.md 21_ROADMAP_AND_BACKLOG.md
  22_RISK_REGISTER.md 23_GLOSSARY.md REQUIREMENTS_TRACEABILITY.md
  KNOWN_ISSUES_AND_TECH_DEBT.md DECISIONS.md SDLC_LOOP_LOG.md SDLC_LOOP_CYCLE.md
  CHANGELOG.md DOC_UPDATE_CHECKLIST.md adr/0000-template.md
)

for f in "${REQUIRED[@]}"; do
  [ -f "$f" ] || err "missing required file: $f"
done

TODAY=$(date +%F)
for f in *.md adr/*.md templates/*.md; do
  [ -f "$f" ] || continue
  head -20 "$f" | grep -q '^title:' || err "$f: missing title in header"
  head -20 "$f" | grep -q '^doc_version:' || err "$f: missing doc_version"
  LU=$(head -20 "$f" | sed -n 's/^last_updated: *//p' | head -1)
  if [ -z "$LU" ]; then err "$f: missing last_updated"; else
    if [ "$(printf '%s\n%s\n' "$TODAY" "$LU" | sort | head -1)" != "$LU" ]; then
      err "$f: last_updated ($LU) is in the future"
    fi
  fi
  grep -qi 'Change History (append-only)' "$f" || err "$f: missing 'Change History (append-only)' section"
done

# Relative link check (markdown links to local files)
for f in *.md; do
  grep -oE '\]\(([^)#]+\.md)(#[^)]*)?\)' "$f" 2>/dev/null | sed -E 's/^\]\(//; s/\)#?.*$//; s/\)$//' | while read -r link; do
    case "$link" in http*|//*) continue;; esac
    base=$(dirname "$f")
    tgt="$base/$link"
    # also allow links into the parent repo (e.g. ../AGENTS.md)
    if [ ! -f "$tgt" ]; then echo "FAIL: $f -> broken link: $link"; fi
  done
done | tee /tmp/linkfails.txt
if [ -s /tmp/linkfails.txt ]; then FAIL=1; fi

# Secret-ish pattern scan (names are OK; block obvious credential values)
if grep -rInE '(sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY)' *.md adr templates 2>/dev/null | grep -v 'example' ; then
  err "possible secret material found in docs"
fi

if [ "$FAIL" -eq 0 ]; then echo "check_docs: PASS ($(ls *.md | wc -l) root docs, $(ls adr/*.md | wc -l) ADRs, $(ls templates/*.md | wc -l) templates)"; fi
exit $FAIL
