"""The Spec of the ClosedLoopTracking fixture (fixtures/ClosedLoop), as the claim reader gives
it, written out so the record and report tests need no rumoca."""

from __future__ import annotations

from fractions import Fraction

from dynacert.spec import sets


def closed_loop_spec(path):
    """`path`: the fixture file, recorded as the spec's source."""
    F = Fraction
    return sets.Spec(
        model="ClosedLoopTracking", source=str(path), plant="plant", plant_class="ClosedLoop",
        assumptions=[
            sets.Interval("c", "plant.c", F(1, 10), F(3, 10), F(1, 5)),
            sets.Box("x0", ("plant.x", "plant.v"), (F(-1, 10), F(-1, 10)), (F(1, 10), F(1, 10)),
                     (F(0), F(0))),
            sets.PeakBounded("d", ("plant.d",), (F(1),)),
            sets.Reference("ref", ("plant.x_ref", "plant.v_ref", "plant.a_ref"), 2, (F(0), F(0)))],
        guarantees=[sets.Bound("e", "plant.x - ref.y[1]", F(1), "REQ-12")])
