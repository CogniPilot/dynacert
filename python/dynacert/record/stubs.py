"""Stand-ins that let `dynacert check|validate|report` run end to end quickly, without searching
or simulating (tests and dry runs). Used only with `--stubs`; everything they produce is marked
`stub` in the record and the report, and none of it can make a verdict "proved" (stubs never
build a Lean theorem).

  StubMethod     a method whose candidate bound is a fixed fraction of each limit
  StubRefuses    a method that always refuses, to exercise refusal reporting
  validate()     a "validator" that reports a fixed fraction of each limit as the worst run
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..methods.contract import YES, Applies, Candidate
from ..spec import sets


# ---- methods ---------------------------------------------------------------------------------

class StubMethod:
    """Claims bound = factor * limit (Bound/Upper) or limit + (1 - factor)|limit| (Lower)."""
    stub = True

    def __init__(self, name: str = "stub", cost: int = 0, factor=Fraction(9, 10)):
        self.name, self.cost, self.factor = name, cost, Fraction(factor)

    def applies(self, model, spec) -> Applies:
        return YES if spec.guarantees else Applies.no("the spec has no guarantees")

    def search(self, model, spec) -> Candidate:
        bounds = {}
        for g in spec.guarantees:
            L = Fraction(g.limit)
            bounds[g.id] = L + (1 - self.factor) * abs(L) if isinstance(g, sets.Lower) \
                else self.factor * L
        return Candidate(self.name, bounds, {"stub": True}, 0.0,
                         ["stub method: bounds are not the result of a search"])

    def emit(self, candidate, model, spec) -> str:
        raise NotImplementedError("stub methods never emit Lean")


class StubRefuses:
    stub = True

    def __init__(self, name: str = "stub-refuses", cost: int = 1,
                 reason: str = "stub: always refuses (exercises refusal reporting)"):
        self.name, self.cost, self.reason = name, cost, reason

    def applies(self, model, spec) -> Applies:
        return Applies.no(self.reason)

    def search(self, model, spec):
        raise AssertionError("not called after a refusal")

    def emit(self, candidate, model, spec):
        raise AssertionError("not called after a refusal")


def methods() -> list:
    """The stub portfolio: two claiming methods of different tightness and one refusal."""
    return [StubMethod("stub-loose", 0, Fraction(19, 20)), StubMethod("stub-tight", 1,
                                                                     Fraction(4, 5)),
            StubRefuses("stub-refuses", 2)]


# ---- validator -------------------------------------------------------------------------------

@dataclass
class StubEvidence:
    worst: float
    runs: int
    method: str = "stub-validator"
    counterexample: str | None = None
    stub: bool = True


def validate(spec, *, kept=None, n: int = 0, seed: int = 0, factor=0.5) -> dict:
    out = {}
    for g in spec.guarantees:
        L = float(g.limit)
        w = L - (1 - factor) * abs(L) if isinstance(g, sets.Lower) else factor * L
        out[g.id] = StubEvidence(w, n)
    return out


# ---- spec reader -----------------------------------------------------------------------------


