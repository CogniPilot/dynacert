"""Switching worst-case-style disturbance simulation (not a proof, not DynaCert's Monte Carlo).

Each run flips every disturbance channel between +bound and -bound with a random period
(0.5-4 s), phase and sign, and records the largest |state| over 12 s. This is how the
"e_x about 0.17 m at 10 %" figure was obtained.

    python3 simulate.py --level 10
    python3 simulate.py --level 3 --runs 60 --motors
"""

import argparse

import numpy as np
from scipy.integrate import solve_ivp

import model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", type=float, default=10, help="disturbance level, percent")
    ap.add_argument("--runs", type=int, default=60)
    ap.add_argument("--T", type=float, default=12.0)
    ap.add_argument("--motors", action="store_true")
    ap.add_argument("--kR", type=float, default=model.DEFAULTS["kR"])
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    W = model.disturbance_bounds(a.level)
    n = model.nstates(a.motors)
    x0 = np.zeros(n)
    rng = np.random.default_rng(a.seed)
    worst = np.zeros(n)
    for _ in range(a.runs):
        sw = rng.uniform(0.5, 4.0)
        ph = rng.uniform(0, sw, 6)
        sg = rng.choice([-1, 1], 6)

        def f(t, x):
            return model.rhs(x, W * sg * np.sign(np.sin(np.pi * (t + ph) / sw) + 1e-12), a.motors, kR=a.kR)

        s = solve_ivp(f, (0, a.T), x0, max_step=0.01, rtol=1e-7, atol=1e-9)
        worst = np.maximum(worst, np.abs(s.y).max(axis=1))

    print(f"level {a.level:g} %  (|w_a| <= {W[0]:g}, |w_omega| <= {W[3]:g}), kR = {a.kR:g}, "
          f"{a.runs} runs of {a.T:g} s")
    print("  max |e_x|, |e_y|, |e_z| :", worst[:3].round(4))
    print("  max |qx|, |qy|          :", worst[6:8].round(4))


if __name__ == "__main__":
    main()
