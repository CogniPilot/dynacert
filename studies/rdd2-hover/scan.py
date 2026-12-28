"""Compose search (and optionally exact rounding) at one disturbance level, without Lean.

Finding the level where the certificate closes by running the full `compose` command at each
level costs about 25 minutes of Lean per try. This runs only the untrusted search, in minutes,
on a copy of the model with the disturbance bounds rewritten. Uses DynaCert 1 internals
(approaches/sector.py), so it may break if those change.

    python3 scan.py 4                       # search only, Rdd2Hover at 4 %
    python3 scan.py 4 --round               # also try exact rounding
    python3 scan.py 3 --motors --kgyro 0 --round

Prints one line starting with LEVEL (search) and, with --round, one starting with ROUND.
"""

import argparse
import re
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "python"))

from dynacert import problem, sector as S                     # noqa: E402
from dynacert.approaches import REGISTRY                        # noqa: E402
from dynacert.approaches.sector import _problem                 # noqa: E402


def variant(src: str, level: float, kgyro: str | None) -> str:
    a, t = level / 100, 5 * level / 100
    src = re.sub(r"(input Real w_a[xyz]\b[^\n]*?bound = )[0-9.eE+-]+", rf"\g<1>{a:g}", src)
    src = re.sub(r"(input Real w_[pqr]\b[^\n]*?bound = )[0-9.eE+-]+", rf"\g<1>{t:g}", src)
    if kgyro is not None:
        src, k = re.subn(r"(parameter Real kgyro = )[0-9.]+", rf"\g<1>{kgyro}", src)
        if not k:
            raise SystemExit("--kgyro needs the motors model")
    return src


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("level", type=float, help="disturbance level, percent (100 = |w_a|<=1, |w_omega|<=5)")
    ap.add_argument("--motors", action="store_true", help="use Rdd2HoverMotors.mo")
    ap.add_argument("--kgyro", help="override kgyro (motors model)")
    ap.add_argument("--round", action="store_true", help="also try exact rounding")
    ap.add_argument("--max-iter", type=int, default=40)
    a = ap.parse_args()

    name = "Rdd2HoverMotors" if a.motors else "Rdd2Hover"
    src = (REPO / "examples" / "aerospace" / f"{name}.mo").read_text()
    tag = f"{name}-l{a.level:g}" + (f"-g{a.kgyro}" if a.kgyro is not None else "")
    work = HERE / "work" / "scan" / tag
    work.mkdir(parents=True, exist_ok=True)
    mo = work / f"{name}.mo"
    mo.write_text(variant(src, a.level, a.kgyro))

    say = lambda s: print(s[:160], flush=True)                  # noqa: E731
    prob = problem.load(mo, None, REPO, verbose=lambda *x: None)
    C = REGISTRY["compose"]
    inst = C() if isinstance(C, type) else C
    sp_ = _problem(prob)
    _, _, chosen = inst._cut(prob, sp_, None)
    t = time.time()
    try:
        res, ts = inst._search(prob, sp_, chosen.parts, types.SimpleNamespace(max_iter=a.max_iter), say)
    except Exception as e:                                      # infeasible, region runs away, crash
        print(f"LEVEL {a.level:g}: FAILED {type(e).__name__}: {e} ({time.time() - t:.0f}s)", flush=True)
        return 1
    print(f"LEVEL {a.level:g}: CLOSED in {ts:.0f}s", {m.name: round(m.support, 5) for m in res.members}, flush=True)
    if not a.round:
        return 0
    cert, res = S.certify_grow(sp_, res, chosen.parts, verbose=say)
    if cert is None:
        print(f"ROUND {a.level:g}: FAILED ({time.time() - t:.0f}s)", flush=True)
        return 1
    print(f"ROUND {a.level:g}:", {n: round(float(b.bound), 5) for (n, _, _), b in zip(sp_.outputs, cert.output_boxes)},
          f"({time.time() - t:.0f}s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
