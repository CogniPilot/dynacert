"""Numpy copy of examples/aerospace/Rdd2Hover.mo and Rdd2HoverMotors.mo.

Independent of DynaCert and rumoca: used for the linearization (poles.py) and the switching-
disturbance simulation (simulate.py). Keep it in sync with the .mo files by hand; the parameter
values and their sources are in the .mo headers.

State order: e_x e_y e_z v_x v_y v_z qx qy qz p q r  (+ dT a_p a_q a_r for the motors model).
Disturbance order: w_ax w_ay w_az w_p w_q w_r.
"""

from __future__ import annotations

import numpy as np

G = 9.80665
M = 2.0
JX = JY = 0.02166666666666667
JZ = 0.04000000000000001

DEFAULTS = dict(
    Kpxy=1.5, Kpz=2.0, Kvxy=2.2, Kvz=2.5,   # LogLinear positionGain_s2, velocityGain_s
    kR=2.0, kpsi=1.0,                       # Rdd2 attitudeGain
    kwxy=20.0, kwz=10.0,                    # Rdd2 rateGain
    tau=1 / 60, kgyro=1.0,                  # motors model only
)


def rhs(x, w, motors: bool = False, **over):
    """dx/dt for state x and disturbance w. Keyword arguments override DEFAULTS."""
    P = {**DEFAULTS, **over}
    Kpxy, Kpz, Kvxy, Kvz = P["Kpxy"], P["Kpz"], P["Kvxy"], P["Kvz"]
    kR, kpsi, kwxy, kwz = P["kR"], P["kpsi"], P["kwxy"], P["kwz"]
    dxy, dz = 0.12 / M, 0.18 / M
    cp = cq = 4 * 0.1 * 0.25 * -0.2 / JX
    cr = 4 * 0.1 * 0.25 * -0.1 / JZ

    ex, ey, ez, vx, vy, vz, qx, qy, qz, p, q, r = x[:12]
    q0 = np.sqrt(1 - qx * qx - qy * qy - qz * qz)
    sx = Kpxy * ex + Kvxy * vx
    sy = Kpxy * ey + Kvxy * vy
    sz = Kpz * ez + Kvz * vz
    b3x = 2 * (qx * qz + q0 * qy)
    b3y = 2 * (qy * qz - q0 * qx)
    b3z = 1 - 2 * (qx ** 2 + qy ** 2)
    T = -sx * b3x - sy * b3y + (G - sz) * b3z
    fbx = -sx * (1 - 2 * (qy ** 2 + qz ** 2)) - sy * 2 * (qx * qy + q0 * qz) + (G - sz) * 2 * (qx * qz - q0 * qy)
    fby = -sx * 2 * (qx * qy - q0 * qz) - sy * (1 - 2 * (qx ** 2 + qz ** 2)) + (G - sz) * 2 * (qy * qz + q0 * qx)
    vb3 = b3x * vx + b3y * vy + b3z * vz
    cmd = np.array([kwxy * (-(kR / G) * fby - p), kwxy * ((kR / G) * fbx - q), kwz * (-2 * kpsi * qz - r)])

    if motors:
        dT, ap, aq, ar = x[12:]
        Ta, al = G + dT, np.array([ap, aq, ar])
        gx, gy, gz = (JZ - JY) / JX, (JX - JZ) / JY, (JY - JX) / JZ
        gyr = P["kgyro"] * np.array([gx * q * r, gy * p * r, gz * p * q])
    else:
        Ta, al, gyr = T, cmd, np.zeros(3)

    dx = [vx, vy, vz,
          Ta * b3x - dxy * vx - (dz - dxy) * b3x * vb3 + w[0],
          Ta * b3y - dxy * vy - (dz - dxy) * b3y * vb3 + w[1],
          Ta * b3z - G - dxy * vz - (dz - dxy) * b3z * vb3 + w[2],
          .5 * (q0 * p + qy * r - qz * q), .5 * (q0 * q + qz * p - qx * r), .5 * (q0 * r + qx * q - qy * p),
          al[0] - gyr[0] + cp * p + w[3], al[1] - gyr[1] + cq * q + w[4], al[2] - gyr[2] + cr * r + w[5]]
    if motors:
        dx += [(T - G - dT) / P["tau"], *((cmd + gyr - al) / P["tau"])]
    return np.array(dx)


def nstates(motors: bool) -> int:
    return 16 if motors else 12


def linearize(motors: bool = False, **over) -> np.ndarray:
    """Jacobian at hover by central differences."""
    n = nstates(motors)
    x0, z, h = np.zeros(n), np.zeros(6), 1e-6
    A = np.zeros((n, n))
    for i in range(n):
        e = np.zeros(n)
        e[i] = h
        A[:, i] = (rhs(x0 + e, z, motors, **over) - rhs(x0 - e, z, motors, **over)) / (2 * h)
    return A


def disturbance_bounds(level_percent: float) -> np.ndarray:
    """level 100 % = |w_a| <= 1 m/s^2, |w_omega| <= 5 rad/s^2 (Quadrotor3D's scale)."""
    a, t = level_percent / 100, 5 * level_percent / 100
    return np.array([a, a, a, t, t, t])
