# DynaCert

DynaCert proves safety bounds for dynamical systems written in Modelica. You give it an
unmodified plant model and a separate spec model that says what is assumed and what must hold.
It gives back a theorem, checked by the Lean 4 kernel, that every trajectory of the plant
satisfies the spec.

```
plant.mo + spec.mo ──rumoca──► Spec.lean   the claim (the only part you need to read)
                        │
        untrusted Python search ──► Cert.lean   exact rational certificate data
                        │
              Lean kernel check ──► theorem certified : problem.Claim
```

DynaCert is under development (`0.0.2`).

## Example

The plant is ordinary Modelica. Nothing in it mentions DynaCert:

```modelica
model MassSpringDamper
  parameter Real m = 1.0, c = 0.2, k = 1.0, kp = 2.0, kd = 0.8;
  input Real d "Disturbance force [N]";
  Real x(start = 0, fixed = true), v(start = 0, fixed = true), F;
equation
  F = -kp*x - kd*v;
  der(x) = v;
  der(v) = (F + d - c*v - k*x) / m;
end MassSpringDamper;
```

The spec instantiates the plant and attaches assumption and guarantee blocks:

```modelica
model MassSpringDamperSpec "Position stays within 1 m under any disturbance up to 1 N"
  DynaCert.Assume.PeakBounded d(bound = 1.0);
  MassSpringDamper plant;
  DynaCert.Guarantee.Bound x(limit = 1.0, id = "MSD-1");
equation
  plant.d = d.y;
  x.u = plant.x;
end MassSpringDamperSpec;
```

```sh
dynacert prove examples/tutorial/MassSpringDamper.mo examples/tutorial/MassSpringDamperSpec.mo -o out/msd
```

```text
lmi: built certified
MSD-1: proved  margin [+0.156, n/a]  (kept 0.8439 from lmi)
```

The result is the theorem that for every measurable disturbance with |d(t)| ≤ 1 N, the mass,
starting at rest, satisfies |x(t)| ≤ 0.8439 m for all time, which meets the 1 m limit.
`docs/tutorial.md` walks through this example in full.

## What a certificate proves

The generated `Spec.lean` states the claim. For every time horizon, every parameter in its
range, every measurable input within its assumed bounds, and every solution starting in the
initial set:

- the state stays inside the model's domain (no square root of a negative number, no division
  by zero), and
- every guarantee holds at every instant.

Outside the claim: whether a solution exists, discrete-time controllers and events (`when`,
resets, sampling), and floating-point simulation. `docs/semantics.md` gives the exact
definitions.

**Trusted:** the Lean definitions that state the claim (`lean/Dynacert/Sem/Expr.lean`,
`Model.lean`, `Spec.lean`), the generated `Spec.lean`, the Lean kernel with Mathlib, and
rumoca's translation from Modelica to an ODE (`docs/transcription.md` collects the evidence for
that step).

**Not trusted:** the Python search and the certificate emitters. A wrong candidate fails the
kernel check; it cannot produce a false theorem. A bound is reported as proved only when its
Lean build succeeds and `#print axioms` lists nothing beyond `propext`, `Classical.choice` and
`Quot.sound`.

## Setup

Requirements: Python 3.11 or later, [elan](https://github.com/leanprover/elan) for Lean, and
about 8 GB of free memory for Lean builds. Developed on Ubuntu 24.04.

```sh
pip install -e .                                   # the dynacert command and Python package
python3 -m dynacert.claim.rumoca_env install       # rumoca 0.11.1 into .rumoca/0.11.1/
cd lean && lake exe cache get && ../scripts/lean-capped.sh lake build    # Lean library, once
```

`scripts/lean-capped.sh` runs Lean under a machine-wide lock and an 8 GB memory cap. All
versions are pinned; see `docs/reproducibility.md`, which also covers the Docker image.

## Commands

```
dynacert prove    [PLANT.mo] SPEC.mo -o OUT    prove every guarantee
dynacert validate [PLANT.mo] SPEC.mo -o OUT    Monte Carlo and falsification inside the assumptions
dynacert report   [PLANT.mo] SPEC.mo -o OUT    OUT/report.pdf from the record
dynacert plot     OUT                          runs and worst cases against the limit and bound
dynacert maximize [PLANT.mo] SPEC.mo --scale BLOCK -o OUT    largest assumption level that still proves
```

`OUT` is a standalone Lean project: `cd OUT && lake build` re-checks the claim and certificate
without the Python package. It also holds `record.json` (every method tried, hashes, versions,
audited axioms) and rumoca's intermediate files. Details are in `docs/cli.md` and
`docs/record.md`.

## Methods

`prove` tries each method, cheapest first. A method either refuses with a reason or returns a
candidate bound.

| Method | Handles | Lean certificate |
|---|---|---|
| `lmi` | linear closed loops, including uncertain parameters | yes |
| `polyhedral` | a single linear model without uncertain parameters | search only, no emitter yet |
| `switched` | `if`-expressions between linear modes | search only, no emitter yet |
| `sector` | nonlinear terms about an equilibrium | yes |
| `compose` | `sector`, split across subsystems | yes |

`lmi`, `sector` and `compose` share one certificate format (QCCert), whose soundness is proved
once in the Lean library. A new model needs certificate data, not a new proof. See
`docs/methods.md` and `docs/qccert.md`.

## Repository layout

| Path | Contents |
|---|---|
| `python/dynacert/` | claim generator, methods, emitters, record, report, validators, CLI |
| `lean/` | the Lean library: claim semantics (`Dynacert/Sem`), QCCert (`Dynacert/QC`) and supporting theory |
| `modelica/DynaCert/` | the `Assume` and `Guarantee` spec blocks |
| `rumoca-targets/` | rumoca code-generation templates for the Lean and sympy exports |
| `examples/` | the tutorial, `ClosedLoop`, `Rdd2Hover`, and a catalog of converted plants |
| `benchmarks/` | ARCH comparison, Modelica coverage, differential testing, kernel scaling |
| `scripts/` | local CI (`ci.sh`), the capped Lean runner, certificate audit |
| `docs/` | design notes and the tutorial |

## Tests

There is no hosted CI. Run the checks locally:

```sh
scripts/ci.sh               # Lean library and axiom check, pytest, rumoca pins
scripts/ci.sh --skip-lean   # without the Lean library build
```

## License

Apache 2.0. See `LICENSE`.
