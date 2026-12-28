"""Symmetry reduction of polytopic LMIs (`dynacert.symmetry`)."""

import itertools
from fractions import Fraction as F

import numpy as np

from dynacert import exact, symmetry as sym
from dynacert.methods import lti


def ring(N, lo=F(1, 2), hi=F(3, 2)):
    """N identical PD-held carts in a ring, each with uncertain friction (2^N corners)."""
    n = 2 * N
    As = []
    for cs in itertools.product([lo, hi], repeat=N):
        A = exact.zeros(n, n)
        for i in range(N):
            x, v = 2 * i, 2 * i + 1
            A[x][v] = F(1)
            A[v][x] = -F(2)
            A[v][v] = -F(2) - cs[i]
            for j in ((i - 1) % N, (i + 1) % N):
                A[v][2 * j] += F(1, 2)
        As.append(A)
    B = [[F(int(r == 2 * j + 1)) for j in range(N)] for r in range(n)]
    return As, B, [F(1, 5)] * N


def test_ring_group_and_orbits():
    As, B, d = ring(3)
    red = sym.find(As, B, d)
    assert red is not None and len(red.group) == 6          # S3 acting on the carts
    assert red.unknowns == 6 and len(red.reps) == 4         # 21 → 6 unknowns, 8 → 4 LMIs
    As4, B4, d4 = ring(4)
    red4 = sym.find(As4, B4, d4)
    assert len(red4.group) == 8 and len(red4.reps) == 6     # dihedral D4: 16 → 6
    for r in red4.reps:                                      # blocks cover the full LMI or
        dims = [Q.shape[1] for Q in red4.blocks(r, As4[r], B4, 0.5)]   # drop repeated copies
        assert sum(dims) <= 12


def test_reduced_matches_full_and_witnesses_are_exact():
    As, B, d = ring(3)
    rows = [[F(int(c == 2 * i)) for c in range(6)] for i in range(3)]
    red = lti.certify_polytopic(As, B, d, output_rows=rows)
    full = lti.certify_polytopic(As, B, d, output_rows=rows, symmetry=False)
    assert red.reduction is not None and full.reduction is None
    assert abs(float(red.level) / float(full.level) - 1) < 1e-3
    for A, W in zip(As, red.witnesses):
        assert exact.check_witness(lti.channel_lmi(A, B, red.P, red.alpha, red.gammas), *W)
    for i, mp in enumerate(red.orbits):                      # Lean's `ofVertex` hypotheses
        if mp is not None:
            assert sym.check_map(mp, As[mp.rep], As[i], B, red.P, red.gammas)
    assert red.reduction.project(red.P) == red.P


def test_free_parameter_cancels():
    """A(θ) = -I + (1 + θ) J: the rotation J commutes with A, the commutant is {aI}, and θ
    enters along the skew J, so both corners share one LMI (and no reflection maps them)."""
    J = [[F(0), F(-1)], [F(1), F(0)]]
    As = [[[F(-1) if i == j else (1 + t) * J[i][j] for j in range(2)] for i in range(2)]
          for t in (F(-1, 2), F(1, 2))]
    B = exact.eye(2)
    red = sym.find(As, B, [1, 1])
    assert red is not None and red.unknowns == 1 and red.reps == [0]
    assert red.free == [(0, 1)] and red.maps[1].delta is not None
    c = lti.certify_polytopic(As, B, [1, 1])
    assert c.orbits[1] is not None
    assert sym.check_map(c.orbits[1], As[0], As[1], B, c.P, c.gammas)
    assert exact.check_witness(lti.channel_lmi(As[1], B, c.P, c.alpha, c.gammas),
                               *c.witnesses[1])


def test_broken_symmetry_is_not_assumed():
    As, B, d = ring(3)
    As = [[list(r) for r in A] for A in As]
    for A in As:                    # cart 1 gets a stiffer station spring
        A[1][0] -= F(1, 10)
    red = sym.find(As, B, d)
    assert red is None or len(red.group) <= 2                # only the swap of carts 2 and 3
    if red is not None:
        for g in red.generators:
            for i, A in enumerate(As):
                assert g.x.conj(A) == As[g.vertex[i]]


def test_continuous_commutant_and_free_reference_rate():
    """SE₂(3)-style coordinates (ξ_R, ξ_v, ξ_p): the SO(3) commutant is P̂ ⊗ I₃ (6 unknowns),
    and the reference angular velocity, entering as I ⊗ skew(ω), cancels."""
    gens = sym.so3_on_blocks(3)
    basis = sym.commutant_float(9, algebra=gens)
    assert len(basis) == 6
    assert sym.free_directions(gens, basis) == [0, 1, 2]
    other = np.zeros((9, 9))
    other[3, 0] = 1.0                                         # not along the symmetry
    assert sym.free_directions([other], basis) == []
