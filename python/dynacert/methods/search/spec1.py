"""DynaCert 1's spec data model, the input of the ported search code.

DynaCert 2 methods read a `dynacert.spec.sets.Spec`; `from_spec` turns it into this view (one
entry per scalar component, the shape `scalarize.spec` produces) so the search code that came
from DynaCert 1 runs unchanged. Methods never read annotations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction


def _num(x) -> Fraction:
    if isinstance(x, bool):
        raise ValueError("expected a number")
    if isinstance(x, (int, Fraction)):
        return Fraction(x)
    if isinstance(x, float):
        return Fraction(repr(x))  # exact decimal reading, like Lean's OfScientific
    return Fraction(str(x))


@dataclass
class Disturbance:
    name: str
    bound: Fraction  # componentwise peak bound |d(t)| ≤ bound
    norm: str | None = None   # "2": `‖d(t)‖ ≤ bound` for an array input (Euclidean ball)
    group: str | None = None  # per-component entry of this array input (set by `scalarize`)


@dataclass
class Uncertain:
    name: str
    lo: Fraction
    hi: Fraction


@dataclass
class Reference:
    name: str
    derivative: str | None  # name of the input that is its derivative
    start: Fraction | None = None  # value at t = 0


@dataclass
class InitialBox:
    name: str
    lo: Fraction
    hi: Fraction


@dataclass
class Spec:
    disturbances: list[Disturbance] = field(default_factory=list)
    certify: list[str] = field(default_factory=list)
    uncertain: list[Uncertain] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    method: str | None = None
    horizon: Fraction | None = None
    initial: list[InitialBox] = field(default_factory=list)  # states started in a box

    @property
    def disturbance_names(self) -> list[str]:
        return [d.name for d in self.disturbances]


# --- DynaCert 2: from the spec data model -------------------------------------------------------

def local_name(name: str, spec, model) -> str:
    """The model-side name of a spec target: `plant.e` -> `e` when the model is the plant
    itself (the 2.0 front end binds blocks to flattened names under the plant instance)."""
    if model.find(name) is not None:
        return name
    pre = (getattr(spec, "plant", "") or "") + "."
    if pre != "." and name.startswith(pre) and model.find(name[len(pre):]) is not None:
        return name[len(pre):]
    return name


def guarantee_targets(spec, model) -> list[str]:
    """Model-side names of every guaranteed output, first-seen order."""
    out = []
    for g in spec.guarantees:
        n = local_name(g.target, spec, model)
        if n not in out:
            out.append(n)
    return out


def from_spec(spec, model) -> Spec:
    """The DynaCert 1 view of a `sets.Spec`: per-component disturbances, uncertain
    parameters, references (one entry per derivative, linked by `derivative`), initial boxes,
    and the certified outputs (targets of the guarantees). A `BallBounded` set becomes one
    `norm = "2"` disturbance on its array (the methods reject it, as DynaCert 1 does)."""
    from ...spec import sets

    loc = lambda n: local_name(n, spec, model)   # noqa: E731
    out = Spec()
    for a in spec.assumptions:
        if isinstance(a, sets.PeakBounded):
            for t, b in zip(a.targets, a.bound):
                out.disturbances.append(Disturbance(loc(t), _num(b)))
        elif isinstance(a, sets.BallBounded):
            v = model.find(loc(a.targets[0])) if a.targets else None
            out.disturbances.append(Disturbance(v.name if v is not None else a.name,
                                                _num(a.radius), "2"))
        elif isinstance(a, sets.Interval):
            out.uncertain.append(Uncertain(loc(a.target), _num(a.min), _num(a.max)))
        elif isinstance(a, sets.Box):
            for t, lo, hi in zip(a.targets, a.min, a.max):
                out.initial.append(InitialBox(loc(t), _num(lo), _num(hi)))
        elif isinstance(a, sets.Reference):
            ts = [loc(t) for t in a.targets]
            for k, t in enumerate(ts):
                st = a.start[k] if k < len(a.start) and a.start[k] is not None else None
                out.references.append(Reference(t, ts[k + 1] if k + 1 < len(ts) else None,
                                                None if st is None else _num(st)))
        else:   # VaryingInterval, ReferenceEnvelope: no DynaCert 1 counterpart
            raise ValueError(f"{type(a).__name__} {a.name}: not supported by the DynaCert 1 "
                             "search code")
    # DynaCert 1 lists references in declaration order (this only orders dict keys)
    order = {v.name: k for k, v in enumerate(model.variables)}
    out.references.sort(key=lambda r: order.get(getattr(model.find(r.name), "name", ""),
                                                 len(order)))
    out.certify = guarantee_targets(spec, model)
    out.horizon = None if spec.horizon is None else _num(spec.horizon)
    return out
