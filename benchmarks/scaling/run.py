#!/usr/bin/env python3
"""Kernel-check scaling benchmark (spec: Kernel-check scaling; evaluation question Q3).

For each member of the synthetic family (``family.py``, plant plus ``DynaCert`` spec) this
times, with DynaCert 2 (this checkout) as ``dynacert prove`` runs it:

* export: ``dynacert.frontend.load`` (the pinned rumoca: compile, provenance, sympy_dae) and
  ``dynacert.claim.build`` (the claim's ``Problem``);
* search: the lmi method (``dynacert.methods.lmi.LMI``: SDP plus exact rounding and the
  rational LDLᵀ PSD witnesses), with and without symmetry reduction;
* emit: ``dynacert.emit`` (Spec plus Cert as one Lean file). The lmi emitter does not emit
  polytopic certificates yet, so the ring cases (uncertain frictions) stop after the search
  (status ``search-only``);
* kernel: ``lean`` on that file against DynaCert 2's built Lean library (``lean/``):
  elaboration plus kernel check, the ``decide +kernel`` side conditions dominate, with peak RSS
  from ``/usr/bin/time -v``.

Every Lean call goes through ``scripts/lean-capped.sh`` (global lock, 8 GB cap). Lock waits are
excluded from the times (``/usr/bin/time`` runs inside the lock). Generated files go into
``work/`` (gitignored).

    /usr/bin/python3 benchmarks/scaling/run.py            # run all pending cases
    /usr/bin/python3 benchmarks/scaling/run.py --plot     # only redraw scaling.png/pdf
    /usr/bin/python3 benchmarks/scaling/run.py --only chain

Results accumulate in ``results.json`` (one record per case, keyed by name); finished cases
are skipped on rerun. A sweep stops at the first case that exceeds the kernel time limit or
the memory cap (recorded as the scaling limit).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                      # this checkout
LEAN = ROOT / "lean"                        # DynaCert 2's Lean library (built)
WORK = HERE / "work"
RESULTS = HERE / "results.json"
CAPPED = ROOT / "scripts" / "lean-capped.sh"
MEM = "8G"
KERNEL_LIMIT_S = 600          # the scaling limit: a kernel check longer than this
SEARCH_LIMIT_S = 3600
# lean/lakefile.toml's leanOptions (lake passes these to every module it builds)
LEAN_OPTS = ["-Dpp.unicode.fun=true", "-DrelaxedAutoImplicit=false",
             "-Dweak.linter.mathlibStandardSet=true", "-Dweak.linter.style.header=false",
             "-DmaxSynthPendingDepth=3"]

sys.path.insert(0, str(HERE))
import family  # noqa: E402

# --- the sweeps ----------------------------------------------------------------------------------
# (case name, family call, symmetry flag). Each sweep is ordered by size; it stops at the limit.
SWEEPS = {
    # vertex count 2^k at fixed n = 12 (ring of 6, first k frictions uncertain), no reduction
    "vertices": [(f"ring6-k{k}", ("ring", 6, k), False) for k in range(0, 7)],
    # symmetric family: ring of N with all N frictions uncertain (2^N vertices, dihedral group)
    "ring-sym": [(f"ringN{N}-sym", ("ring", N, N), True) for N in range(3, 9)],
    "ring-nosym": [(f"ringN{N}-nosym", ("ring", N, N), False) for N in range(3, 9)],
    # state dimension n = 2N, one vertex
    "chain": [(f"chain-N{N}", ("chain", N), False) for N in (1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 32)],
}


def _model(spec):
    if spec[0] == "chain":
        return family.chain(spec[1])
    return family.ring(spec[1], spec[2])


# --- DynaCert 2 ----------------------------------------------------------------------------------

def _dc2():
    if str(ROOT / "python") not in sys.path:
        sys.path.insert(0, str(ROOT / "python"))
    from dynacert import claim, emit, frontend
    from dynacert.emit import project
    from dynacert.methods import lmi
    return frontend, claim, lmi, emit, project


def _bits(fr) -> int:
    return Fraction(fr).denominator.bit_length()


def witness_stats(cert) -> dict:
    """Size of the PSD witnesses the kernel has to check (where `decide +kernel` time goes)."""
    if hasattr(cert, "witnesses"):
        ws = [w for w in cert.witnesses if w is not None]
    else:
        ws = [(cert.lmi_L, cert.lmi_d)]
    nnz, maxbits, tot = 0, 0, 0
    for L, d in ws:
        for r in L:
            for v in r:
                if v != 0:
                    nnz += 1
                    b = _bits(v)
                    maxbits = max(maxbits, b)
                    tot += b
        for v in d:
            maxbits = max(maxbits, _bits(v))
    pbits = max(_bits(v) for r in cert.P for v in r)
    return {"witness_den_digits_max": int(maxbits * 0.30103) + 1,
            "int_str_limit_exceeded": maxbits * 0.30103 > 4300,   # Python's int->str limit
            "witnesses": len(ws), "witness_nnz": nnz, "witness_den_bits_max": maxbits,
            "witness_den_bits_mean": round(tot / nnz, 1) if nnz else 0, "P_den_bits_max": pbits}


def search_case(name: str, spec, symmetry: bool) -> dict:
    """Generate, load, search, emit; writes work/<name>/Cert.lean (Spec and Cert in one file)."""
    frontend, claim_mod, lmi, emit, project = _dc2()
    # witness denominators pass Python's 4300-digit int->str limit from n ~ 24; lifted here
    sys.set_int_max_str_digits(0)
    d = WORK / name
    if d.exists():
        shutil.rmtree(d)
    mname, src = _model(spec)
    mo = family.write(d, (mname, src))
    rec = {"case": name, "model": mname, "family": spec[0], "symmetry": symmetry}
    t = time.perf_counter()
    p = frontend.load(str(mo))
    rec["export_s"] = time.perf_counter() - t
    t = time.perf_counter()
    cl = claim_mod.build(str(mo))
    pb = lmi.linear_problem(p.model, p.spec)
    rec["problem_s"] = time.perf_counter() - t
    rec["n"] = len(pb.coords)
    rec["m"] = len(pb.dists)
    rec["vertices"] = 1 if pb.vertices is None else len(pb.vertices)
    t = time.perf_counter()
    cand = lmi.LMI(symmetry=symmetry).search(p.model, p.spec)
    rec["search_s"] = time.perf_counter() - t
    if cand is None:
        rec["status"] = "search-failed"
        return rec
    cert = cand.data["certificate"]
    red = getattr(cert, "reduction", None)
    rec["reduced"] = red is not None
    if red is not None:
        rec["group_order"] = None if red.group is None else len(red.group)
        rec["orbits"] = len(red.reps)
    rec["bounds"] = [float(b.bound) for b in cert.boxes]
    rec.update(witness_stats(cert))
    t = time.perf_counter()
    try:
        cert_txt = emit.emit(cand, cl.problem, p.model)
    except emit.EmitError as e:
        rec["status"] = "search-only"
        rec["emit_error"] = str(e)
        return rec
    rec["emit_s"] = time.perf_counter() - t
    text = project.single_file(project.spec_lean(cl.problem), cert_txt)
    (d / "Cert.lean").write_text(text)
    rec["cert_bytes"] = len(text.encode())
    rec["status"] = "searched"
    return rec


# --- Lean ----------------------------------------------------------------------------------------

_LEAN_ENV: dict | None = None


def lean_env() -> dict:
    """LEAN_PATH and the lean binary of DynaCert 2's lake project (read via `lake env`)."""
    global _LEAN_ENV
    if _LEAN_ENV is None:
        cache = WORK / "lean_env.json"
        if cache.exists():
            _LEAN_ENV = json.loads(cache.read_text())
        else:
            r = subprocess.run([str(CAPPED), "-m", "2G", "lake", "env", "sh", "-c",
                                'printf "%s\\n%s\\n" "$LEAN_PATH" "$(command -v lean)"'],
                               cwd=LEAN, capture_output=True, text=True, check=True)
            lp, lean = r.stdout.strip().splitlines()[-2:]
            _LEAN_ENV = {"LEAN_PATH": lp, "lean": lean}
            WORK.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(_LEAN_ENV, indent=1))
    return _LEAN_ENV


_TIME_RE = {
    "wall": re.compile(r"Elapsed \(wall clock\) time \(h:mm:ss or m:ss\): (.*)"),
    "rss_kb": re.compile(r"Maximum resident set size \(kbytes\): (\d+)"),
    "user": re.compile(r"User time \(seconds\): ([\d.]+)"),
}


def _wall(s: str) -> float:
    parts = [float(p) for p in s.strip().split(":")]
    v = 0.0
    for p in parts:
        v = v * 60 + p
    return v


def lean_compile(mod_file: Path, timeout_s: int, profile: bool = False,
                 extra: list | None = None) -> dict:
    """`lean` on one file under the cap; returns wall s, peak RSS, exit status."""
    env_ = lean_env()
    env = dict(os.environ, LEAN_PATH=env_["LEAN_PATH"])
    cmd = [str(CAPPED), "-m", MEM, "timeout", str(timeout_s), "/usr/bin/time", "-v",
           env_["lean"], *LEAN_OPTS]
    if profile:
        cmd += ["-Dprofiler=true", "-Dprofiler.threshold=1000"]
    cmd += extra or []
    cmd.append(str(mod_file))
    t = time.perf_counter()
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    outer = time.perf_counter() - t
    out = r.stdout + r.stderr
    rec = {"rc": r.returncode, "outer_s": outer}
    m = _TIME_RE["wall"].search(out)
    if m:
        rec["wall_s"] = _wall(m.group(1))
    m = _TIME_RE["rss_kb"].search(out)
    if m:
        rec["peak_rss_mb"] = int(m.group(1)) / 1024
    if r.returncode != 0:
        errs = [ln for ln in out.splitlines() if "error" in ln]
        rec["error"] = "\n".join(errs[:20]) or out[-2000:]
    if profile:
        rec["profile"] = _profile(out)
    return rec


def _profile(out: str) -> dict:
    """Lean's cumulative profile ("type checking 12.3s", "tactic execution 4s", ...)."""
    prof = {}
    if "cumulative profiling times" not in out:
        return prof
    tail = out.split("cumulative profiling times:", 1)[1]
    for ln in tail.splitlines():
        m = re.match(r"\s+(.+?) ([\d.]+)(ms|s)$", ln)
        if m:
            v = float(m.group(2)) / (1000 if m.group(3) == "ms" else 1)
            prof[m.group(1)] = round(v, 3)
    return prof


def kernel_case(rec: dict) -> dict:
    d = WORK / rec["case"]
    r = lean_compile(d / "Cert.lean", KERNEL_LIMIT_S + 60, profile=True)
    # baseline: the same imports and nothing else (import time and the RSS of the loaded
    # environment, mostly Mathlib's mmapped oleans)
    imports = [ln for ln in (d / "Cert.lean").read_text().splitlines()
               if ln.startswith("import ")]
    base = d / "Baseline.lean"
    base.write_text("\n".join(imports) + "\n")
    b = lean_compile(base, 600)
    rec["baseline_s"] = b.get("wall_s")
    rec["baseline_rss_mb"] = b.get("peak_rss_mb")
    rec["kernel_s"] = r.get("wall_s", r["outer_s"])
    rec["kernel_peak_rss_mb"] = r.get("peak_rss_mb")
    rec["kernel_profile"] = r.get("profile", {})
    if r["rc"] == 0:
        rec["status"] = "ok" if rec["kernel_s"] <= KERNEL_LIMIT_S else "over-time"
    elif (r["rc"] in (124, 137, -9) or "out of memory" in r.get("error", "").lower()
          or "peak_rss_mb" not in r):   # no /usr/bin/time report: the capped scope was killed
        rec["status"] = ("limit-time" if r["rc"] == 124 or rec["kernel_s"] >= KERNEL_LIMIT_S
                         else "limit-memory")
        rec["lean_error"] = r.get("error", "")[:2000]
    else:
        rec["status"] = "lean-error"
        rec["lean_error"] = r.get("error", "")[:2000]
    return rec


# --- driver --------------------------------------------------------------------------------------

def load_results() -> dict:
    if RESULTS.exists():
        return {r["case"]: r for r in json.loads(RESULTS.read_text())["cases"]}
    return {}


def save_results(res: dict):
    meta = {"kernel_limit_s": KERNEL_LIMIT_S, "memory_cap": MEM,
            "dynacert_commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                               capture_output=True, text=True).stdout.strip(),
            "machine": os.uname().nodename}
    RESULTS.write_text(json.dumps({"meta": meta, "cases": list(res.values())}, indent=1))


def run_search_subprocess(name: str, spec, symmetry: bool) -> dict:
    """The search in a child process, so a runaway search is bounded by SEARCH_LIMIT_S."""
    # capped like every heavy run (global lock, memory cap); the timeout runs inside the lock
    cmd = [str(CAPPED), "-m", "4G", "timeout", "-s", "KILL", str(SEARCH_LIMIT_S),
           sys.executable, str(Path(__file__).resolve()), "--search-one", name,
           json.dumps([list(spec), symmetry])]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode in (137, -9):
        return {"case": name, "status": "limit-search (time or 4 GB)", "search_s": SEARCH_LIMIT_S}
    if r.returncode != 0:
        return {"case": name, "status": "search-error", "error": (r.stdout + r.stderr)[-3000:]}
    return json.loads(r.stdout.strip().splitlines()[-1])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="sweeps to run (default: all)")
    ap.add_argument("--plot", action="store_true", help="only redraw the plot")
    ap.add_argument("--redo", nargs="*", default=[], help="cases to rerun")
    ap.add_argument("--search-one", nargs=2, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.search_one:
        name, payload = a.search_one
        spec, sym = json.loads(payload)
        print(json.dumps(search_case(name, tuple(spec), sym)))
        return 0
    res = load_results()
    if not a.plot:
        for sweep, cases in SWEEPS.items():
            if a.only and sweep not in a.only:
                continue
            for name, spec, sym in cases:
                if name in res and name not in a.redo and res[name]["status"] not in (
                        "search-error", "lean-error"):
                    st = res[name]["status"]
                    print(f"[{sweep}] {name}: cached ({st})", flush=True)
                    if st.startswith("limit") or st == "over-time":
                        break
                    continue
                print(f"[{sweep}] {name}: search", flush=True)
                rec = run_search_subprocess(name, spec, sym)
                rec["sweep"] = sweep
                if rec["status"] == "searched":
                    print(f"[{sweep}] {name}: n={rec['n']} V={rec['vertices']} "
                          f"search {rec['search_s']:.1f}s cert {rec['cert_bytes']} B; kernel",
                          flush=True)
                    rec = kernel_case(rec)
                res[name] = rec
                save_results(res)
                print(f"[{sweep}] {name}: {rec['status']} kernel {rec.get('kernel_s')} s "
                      f"rss {rec.get('kernel_peak_rss_mb')} MB", flush=True)
                if rec["status"] not in ("ok", "search-only"):
                    break   # scaling limit (or failure) reached for this sweep
    import plot
    plot.plot(res, HERE / "scaling")
    return 0


if __name__ == "__main__":
    sys.exit(main())
