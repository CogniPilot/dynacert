"""Closed-loop poles at hover, and how they move with the tilt gain kR.

    python3 poles.py                 # RDD2 gains, full spectrum, then a kR scan
    python3 poles.py --motors        # the 16-state motors model
"""

import argparse

import numpy as np

import model


def fmt(ev):
    return "  ".join(f"{z.real:+.3f}{z.imag:+.3f}i" if abs(z.imag) > 1e-9 else f"{z.real:+.3f}"
                     for z in sorted(ev, key=lambda z: (-z.real, z.imag)))


def damping(z):
    return -z.real / abs(z) if abs(z) > 0 else 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--motors", action="store_true")
    a = ap.parse_args()

    ev = np.linalg.eigvals(model.linearize(a.motors))
    print("Full spectrum at hover (RDD2 gains, kR = 2):")
    print(" ", fmt(ev))
    slow = max(ev, key=lambda z: z.real)
    print(f"  slowest mode {slow.real:+.3f} ± {abs(slow.imag):.3f}i, damping ratio {damping(slow):.2f}\n")

    print("Outer position loop alone, tilt assumed instant (s^2 + Kv s + Kp = 0):")
    print(" ", fmt(np.roots([1, model.DEFAULTS["Kvxy"], model.DEFAULTS["Kpxy"]])), "\n")

    print("Slowest modes against tilt gain kR (other gains RDD2's):")
    print(f"  {'kR':>4}  {'slowest':>20}  {'zeta':>5}")
    for kR in (1, 2, 3, 4, 6, 8, 10):
        ev = np.linalg.eigvals(model.linearize(a.motors, kR=kR))
        s = max(ev, key=lambda z: z.real)
        print(f"  {kR:>4}  {s.real:+8.3f} ± {abs(s.imag):6.3f}i  {damping(s):5.2f}")


if __name__ == "__main__":
    main()
