#!/usr/bin/env bash
# DynaCert 2 local CI (there is no hosted CI). Run from anywhere:
#
#   scripts/ci.sh                 # every step
#   scripts/ci.sh --skip-lean     # skip the Lean library build and axiom check
#   scripts/ci.sh --skip-rumoca   # skip the rumoca pin check (e.g. rumoca not installed)
#
# Steps: (1) Lean library build + axiom check, (2) Python tests, (3) rumoca version/prelude
# check. Generated certificates are standalone projects (`dynacert prove -o OUT`), audited and
# built by `dynacert prove` itself.
# Every lake/lean call goes through scripts/lean-capped.sh (machine-wide lock, memory cap).
# Pins are documented in docs/reproducibility.md; update both together.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CAPPED="$ROOT/scripts/lean-capped.sh"
PY="${DYNACERT_PYTHON:-/usr/bin/python3}"
# Parallel Lean processes inside one lake build. Each Mathlib-importing process is ~1-2 GB
# resident, so 3 fits the 8 GB cap; lake's default (one per core) gets OOM-killed.
export LEAN_NUM_THREADS="${LEAN_NUM_THREADS:-3}"
LEAN_MEM="${DYNACERT_LEAN_MEM:-8G}"

# ---- rumoca pin -------------------------------------------------------------------------
# The rumoca release is pinned in python/dynacert/claim/rumoca_env.py (RUMOCA_VERSION) and
# installed with `python -m dynacert.claim.rumoca_env install`; DynaCert's code-generation
# targets are in rumoca-targets/. sha256 of the release's rumoca-linux-x86_64 CLI:
RUMOCA_CLI_SHA256="c3ab50efac53c59594b01c4a6e8e4f116fe56678626b9a22c418a245852b36e6"

skip_lean=0 skip_rumoca=0
for a in "$@"; do
  case "$a" in
    --skip-lean) skip_lean=1 ;;
    --skip-rumoca) skip_rumoca=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "ci.sh: unknown option $a" >&2; exit 2 ;;
  esac
done

failed=()
step() { printf '\n==== %s ====\n' "$*"; }
fail() { echo "FAIL: $*"; failed+=("$*"); }
t0=$SECONDS

# ---- 1. Lean library ----------------------------------------------------------------------
if (( ! skip_lean )); then
  step "Lean library build (cap $LEAN_MEM, $LEAN_NUM_THREADS threads)"
  free -g | sed -n '1,2p'
  cd "$ROOT/lean"
  ts=$SECONDS
  if "$CAPPED" -m "$LEAN_MEM" lake build Dynacert Rumoca; then
    echo "library built in $((SECONDS - ts)) s"
  else
    fail "lake build Dynacert Rumoca"
  fi

  step "Trust policy: sources"
  # Token check of the library sources (comments and strings stripped by audit_cert's tokenizer).
  "$PY" - "$ROOT/lean" <<'PYEOF' || fail "sorry/admit/native_decide/axiom in lean/ sources"
import sys, importlib.util, pathlib
root = pathlib.Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("audit_cert", root.parent / "scripts" / "audit_cert.py")
audit = importlib.util.module_from_spec(spec); sys.modules["audit_cert"] = audit
spec.loader.exec_module(audit)
bad = {"sorry", "admit", "native_decide", "axiom", "sorryAx", "ofReduceBool"}
hits = [f"{f}:{t.line}: {t.text}" for d in ("Dynacert", "Rumoca")
        for f in sorted((root / d).rglob("*.lean"))
        for t in audit.tokenize(f.read_text(encoding="utf-8")) if t.text in bad]
print("\n".join(hits) if hits else "no sorry, admit, native_decide or axiom in lean/Dynacert, lean/Rumoca")
sys.exit(1 if hits else 0)
PYEOF

  step "Trust policy: axioms of every library declaration"
  # AxiomCheck.lean imports Dynacert; add every Rumoca module (Rumoca/Fn grows with models).
  { find Rumoca -name '*.lean' | sort | sed 's|/|.|g; s|\.lean$||; s|^|import |'
    grep -v '^import' AxiomCheck.lean; } > .lake/AxiomCheckAll.lean
  sed -i '1i import Dynacert' .lake/AxiomCheckAll.lean
  if ! "$CAPPED" -m "$LEAN_MEM" lake env lean .lake/AxiomCheckAll.lean; then
    fail "axiom check"
  fi
  cd "$ROOT"
fi

# ---- 2. Python tests ----------------------------------------------------------------------
step "Python tests"
( cd "$ROOT" && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$PY" -m pytest python/tests -q \
    -p no:cacheprovider ) || fail "pytest"

# ---- 3. rumoca pin ------------------------------------------------------------------------
if (( ! skip_rumoca )); then
  step "rumoca pin"
  # version, CLI, targets and binding as DynaCert resolves them (rumoca_env)
  if ! env=$(cd "$ROOT/python" && "$PY" -c '
from dynacert.claim import rumoca_env as r
import importlib.metadata as m
p = r.ensure()
r.binding()
print(r.RUMOCA_VERSION, p["bin"], p["targets"], m.version("rumoca"), sep="\n")'); then
    echo "$env"; fail "rumoca not found (python -m dynacert.claim.rumoca_env install)"
  else
    { read -r want; read -r cli; read -r targets; read -r pv; } <<< "$env"
    v=$("$cli" --version)
    s=$(sha256sum "$cli" | cut -d' ' -f1)
    echo "rumoca CLI: $cli ($v, sha256 ${s:0:16}); Python binding: $pv"
    [[ "$v" == "rumoca $want" ]] || fail "rumoca CLI version $v != rumoca $want"
    [[ "$pv" == "$want" ]] || fail "rumoca Python binding $pv != $want"
    if [[ "$(uname -sm)" == "Linux x86_64" && -z "${DYNACERT_RUMOCA:-}" ]]; then
      [[ "$s" == "$RUMOCA_CLI_SHA256" ]] || fail "rumoca CLI sha256 differs from the pin"
    fi
    tmp=$(mktemp -d)
    printf 'model Tiny\n  Real x(start = 1);\nequation\n  der(x) = -x;\nend Tiny;\n' > "$tmp/Tiny.mo"
    if "$cli" compile "$tmp/Tiny.mo" --model Tiny --target "$targets/lean_dae" \
        --output "$tmp/out" > "$tmp/log" 2>&1; then
      if cmp -s "$tmp/out/Rumoca/Prelude.lean" "$ROOT/lean/Rumoca/Prelude.lean"; then
        echo "Rumoca/Prelude.lean matches rumoca's output ($(sha256sum "$ROOT/lean/Rumoca/Prelude.lean" | cut -c1-16))"
      else
        fail "rumoca emits a different Rumoca/Prelude.lean than lean/Rumoca/Prelude.lean"
      fi
    else
      cat "$tmp/log"; fail "rumoca lean_dae export of a one-state model"
    fi
    rm -rf "$tmp"
  fi
fi

# ---- summary ----------------------------------------------------------------------------
step "Summary ($((SECONDS - t0)) s)"
if (( ${#failed[@]} )); then
  printf 'FAILED: %s\n' "${failed[@]}"
  exit 1
fi
echo "all steps passed"
