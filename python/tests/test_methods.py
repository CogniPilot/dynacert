"""D7: the ported searches on the converted DynaCert 1 examples (`examples/converted`).

Each model is loaded the way `dynacert prove` loads it (`dynacert.frontend.load`). The expected
bounds are the ones DynaCert 1 certified for the same models (its `certificates.json`),
reproduced exactly by the ported search.
"""

from __future__ import annotations

import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # this checkout, not DynaCert 1's

from dynacert import methods  # noqa: E402
from dynacert.methods.common import clear_cache  # noqa: E402
from dynacert.spec import sets  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
CONVERTED = EXAMPLES / "converted"
SPEC = {"ClosedLoop": "ClosedLoopTracking.mo"}

#: DynaCert 1's certified bounds, by (model, method), keyed by guarantee name.
DC1 = {
    ("ClosedLoop", "lmi"): {"e": F(5649, 6695), "ev": F(7281, 5089)},
    ("ClosedLoop", "polyhedral"): {"e": F(828123, 1000000), "ev": F(1421883, 1000000)},
    ("AsymmetricDamper", "switched"): {"x": F(2993, 6627), "v": F(3583, 4007)},
    ("InvertedPendulumHold", "sector"): {"th": F(71313, 1000000), "w": F(105847, 500000)},
    ("CartRingUncertain", "lmi"): {f"x{i}": F(2461, 7330) for i in range(1, 5)},
}


def problem(name):
    from dynacert import frontend
    from dynacert.claim import rumoca_env
    try:
        rumoca_env.ensure()
    except rumoca_env.RumocaMissing as e:
        pytest.skip(str(e))
    p = frontend.load(str(CONVERTED / name / SPEC.get(name, f"{name}Guarantees.mo")))
    return p.model, p.spec


def old_bounds(name, method):
    return {f"REQ-{name}-{k}": v for k, v in DC1[name, method].items()}


def run(name, method):
    m, s = problem(name)
    meth = methods.REGISTRY[method]
    ok = meth.applies(m, s)
    assert ok, ok.reason
    cand = meth.search(m, s)
    assert cand is not None and cand.method == method
    clear_cache()
    return cand


@pytest.mark.parametrize("name,method", [
    ("ClosedLoop", "lmi"),
    ("ClosedLoop", "polyhedral"),
    ("AsymmetricDamper", "switched"),
    ("InvertedPendulumHold", "sector"),
])
def test_matches_dynacert1(name, method):
    assert run(name, method).bounds == old_bounds(name, method)


def test_symmetry_reduction_cart_ring():
    cand = run("CartRingUncertain", "lmi")
    assert cand.bounds == old_bounds("CartRingUncertain", "lmi")
    sym = cand.data["symmetry"]
    assert sym["vertices"] == len(cand.data["vertices"]) and sym["generators"]
    assert len(sym["representatives"]) < sym["vertices"]


def test_portfolio_order_and_emit():
    names = [m.name for m in methods.portfolio()]
    assert names == ["lmi", "polyhedral", "switched", "sector", "compose"]
    m, s = problem("ClosedLoop")
    with pytest.raises(NotImplementedError):
        methods.REGISTRY["lmi"].emit(None, m, s)


def test_refusals_are_readable():
    m, s = problem("ClosedLoop")
    sw = methods.REGISTRY["switched"].applies(m, s)
    assert not sw and "not a switched model" in sw.reason
    sec = methods.REGISTRY["sector"].applies(m, s)
    assert not sec and "references are not supported" in sec.reason
    m, s = problem("InvertedPendulumHold")
    lin = methods.REGISTRY["lmi"].applies(m, s)
    assert not lin and "not linear" in lin.reason
    clear_cache()


def test_bounds_follow_guarantee_kind():
    """Upper keeps b, Lower gets -b, ids are the spec's (not the output names)."""
    m, s = problem("ClosedLoop")
    s.guarantees = [sets.Upper("u", "plant.e", 10, "e_up"),
                    sets.Lower("l", "plant.e", -10, "e_lo"),
                    sets.Bound("b", "plant.ev", 1, "ev_peak")]
    cand = methods.REGISTRY["lmi"].search(m, s)
    old = DC1["ClosedLoop", "lmi"]
    assert cand.bounds == {"e_up": old["e"], "e_lo": -old["e"], "ev_peak": old["ev"]}
    assert any("ev_peak" in n for n in cand.notes)     # 1.43 > limit 1
    clear_cache()


# --- automatic coordinate closure (DynaCert 2) ----------------------------------------------


def test_closure_matches_explicit_frame():
    """Guaranteeing only e: the frame closes with der(e) = v - v_ref, the coordinate DynaCert 1
    needed `certify ev` for; the e bound is DynaCert 1's."""
    m, s = problem("ClosedLoop")
    s.guarantees = [g for g in s.guarantees if g.id == "REQ-ClosedLoop-e"]
    cand = methods.REGISTRY["lmi"].search(m, s)
    assert cand.data["coords"] == ["plant.e", "der(plant.e)"]
    assert cand.bounds == {"REQ-ClosedLoop-e": DC1["ClosedLoop", "lmi"]["e"]}
    clear_cache()


def test_closure_refuses_with_reason():
    """y = x - x_ref/2 is no tracking error: its second derivative keeps a_ref/2, which nothing
    bounds, so the frame cannot close."""
    import dataclasses

    import sympy as sp

    m, s = problem("ClosedLoop")
    y = sp.Symbol("y")
    e = m.var("plant.e")
    m = dataclasses.replace(
        m, variables=m.variables + [dataclasses.replace(e, name="y", symbol=y, annotations={})],
        equations=m.equations + [sp.Eq(y, m.var("plant.x").symbol
                                       - m.var("plant.x_ref").symbol / 2)])
    s.guarantees = [sets.Bound("y", "y", INF, "y")]
    ok = methods.REGISTRY["lmi"].applies(m, s)
    assert not ok and "y's derivatives depend on the free reference input" in ok.reason
    clear_cache()


INF = float("inf")


@pytest.mark.skipif(not (EXAMPLES / "ClosedLoop" / "ClosedLoopTracking.mo").exists(),
                    reason="example not present")
def test_closed_loop_tracking_frontend():
    from dynacert import frontend

    p = frontend.load(EXAMPLES / "ClosedLoop" / "ClosedLoopTracking.mo")
    lmi = methods.REGISTRY["lmi"]
    assert lmi.applies(p.model, p.spec)
    cand = lmi.search(p.model, p.spec)
    assert cand.data["coords"] == ["e.u", "der(e.u)"]
    assert cand.bounds == {"REQ-12": F(1349, 1445)}      # within limit 1.0
    poly = methods.REGISTRY["polyhedral"].applies(p.model, p.spec)
    assert not poly and "uncertain parameters" in poly.reason
    clear_cache()
