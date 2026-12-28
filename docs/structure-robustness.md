# Problem: methods depend on how a model is written

Status: problem statement and proposal, 2026-11-07. Nothing here is implemented yet.

## The problem

dynacert's certificate methods only apply to models written in a particular form. Two models
with the same dynamics can get different verdicts, one certified and one "not applicable".
The only difference is how the equations, variables or components are written. A person
writing Modelica has no way to know which form a method expects. The claim being certified
doesn't change between the two forms, only whether dynacert recognizes them.

The cause is that each method has its own recognizer, and several of those check the text of
the model rather than its dynamics.

| Where | What it checks | What it misses |
|---|---|---|
| `lie` (`emit_lie.recognize`) | Regex matches on rumoca's Lean equation text (e.g. `• (p\.\S+) • x\.`) for one body-frame PD law and inverse-square gravity | Any other controller, an equivalent rearrangement of the same PD law, constant gravity |
| `so3` / `se23` discovery (`structure.py`) | A `Real R[3,3]` state with `Ṙ = R·skew(ω)` | The same vehicle with quaternion attitude: `quaternion` is report-only (docs/structure.md) |
| `lmi` (`pipeline.linear_problem`) | Certified outputs that are already linear in states and references; uncertain parameters only in `A` | An output defined through a different but equivalent frame; an uncertain parameter that can be moved out of `B` by a change of variables (`UncertainInputRejected`) |
| `sector` (`sector.py`, `emit_sector.py`) | Term-by-term matching of residuals to atoms | Equivalent arrangements of the same nonlinearity; several of the known defects in docs/capabilities.md are of this kind |
| Symmetry reduction (`symmetry.py`, docs/symmetry.md) | Signed permutations of `lmi`'s vertex matrices | Every model that `lmi` doesn't accept first. `Quadrotor3D` has equal x/y gains and bounds and mirrored roll/pitch loops, so a 90° yaw symmetry is likely, but it is certified by `compose`, which never calls the detector |

Each recognizer was written for the first model that needed it. Together they make the set of
certifiable models a set of specific ways of writing models, not a class of dynamics.

## Why it matters

- **Users.** A model fails for reasons unrelated to its physics. The fix is to rewrite the model
  until a recognizer accepts it, which is the per-model work that
  [generality.md](generality.md) and the "no new proof per model" rule try to remove.
- **Coverage claims.** "dynacert certifies linear tracking loops" really means "loops written in
  error coordinates the way the examples are". There is no measurement of how wide the gap is.
- **Composition.** A structure found by one method is not available to the others. The
  symmetry detector sits inside `lmi`, the Lie detector feeds only `lie`, and layers feed only
  `layered`.

## What does not change

Soundness is not at risk. Recognizers are untrusted, and every structure a certificate uses is
re-proved in a generated link file from rumoca's `Equations`. A recognizer that misses a
structure costs a certificate, and one that is wrong fails the Lean build. The problem is
coverage, not correctness.

## Proposal

### 1. Measure the problem with rewrite tests

Take every certified example and generate rewrites that keep the dynamics the same:

| Rewrite | Example |
|---|---|
| Equation order, algebraic variables added or eliminated | `u = -k*x; der(v) = u` vs `der(v) = -k*x` |
| Scalars ↔ arrays | `x1, x2, x3` vs `x[3]` |
| Flat ↔ components and connectors | one model vs `Cart c[4]` with `connect` |
| Attitude representation | `R[3,3]` vs quaternion vs Euler angles where valid |
| Parametrization | `k/m` vs `k*im`; gains given directly vs through natural frequency |
| Coordinates | permuted states, states in a rotated frame, outputs as error vs absolute with a reference |

For each original/rewrite pair, record whether the same methods apply and whether the bounds
match, allowing for rounding. The pass rate is the robustness number. Each failure points to the
recognizer responsible, so the list of failures says which recognizer to fix first.

This is cheap, needs no new Lean, and gives a baseline to check later work against.

### 2. Find structure from the dynamics, not the text

Discovery would run once, on the eliminated vector field `ẋ = f(x, u, θ)` (and on the
as-written form where elimination hides structure, as Lie kinematics already require). It
tests properties of `f` directly: numerically at random points first, then symbolically to
confirm.

| Property | Test |
|---|---|
| Affine or polynomial in a set of variables | finite differences or `sympy.Poly` degree on `f` |
| Dependency graph: cascades, layers | `∂f/∂x` sparsity |
| Symmetry | `f(Gx, G_w w, h·θ) = G f(x, w, θ)` for candidate `G`: signed permutations, rotations about axes the model defines |
| Lie-group kinematics | the identity `Ṙ = R·skew(ω)` (or the quaternion equivalent) as a property of `f`, under any naming |
| Group affinity, conserved quantities | the existing gnc_lean tests (`group_affine_iff`), applied to `f` |
| Sector-bounded residuals | after removing the exact linear part, which atoms remain |

The result is one **model profile**:

- the structures found, each with the change of variables it needs;
- which methods each structure enables;
- near misses, with a reason ("linear except `sin(th)` in `der(w)`"; "x/y symmetric except
  `w_ax` and `w_ay` bounds differ").

Near misses replace the current one-line "not applicable" messages. They tell the user exactly
what stands in the way.

### 3. Methods take the profile, not the model

`lmi`, `sector`, `compose`, `lie` and symmetry reduction would take the profile's normal form as
input, not the original model. The Lean side already has the right shape: a generated link
proves `Equations ⇒ structured form`, and the bound is pulled back to the unchanged
`Spec.Claim`. Links built from Python coefficients and a fixed tactic set (`linear_combination`,
`decide +kernel`) don't depend on how the model was written, so one link generator per kind of
transform serves every way of writing it.

## Open problems

- **Non-polynomial changes of variables.** Quaternion ↔ rotation matrix and Euler angles
  need library lemmas that relate the forms, proved once per representation, before a link can
  use them.
- **Search cost.** Candidate symmetry groups and coordinate frames have to come from somewhere.
  Signed permutations can be searched directly. Rotations should come from axes the model
  already contains (thrust direction, gravity).
- **Elimination.** Fully eliminating large models is slow in sympy (about 10 minutes for the
  full-stack quadrotor) and can hide structure. Numeric tests on `f` avoid most of this, but the
  symbolic confirmation step still needs it.
- **What counts as the same model.** Rewrites must keep `Spec.Claim` the same, or the
  comparison in step 1 is meaningless. Certified outputs and annotations have to be carried
  through each rewrite.

## Suggested order

1. Rewrite benchmark (step 1), run on the current examples to get a baseline.
2. Profile with the numeric property tests, report-only at first, run next to the existing
   discovery so the two can be compared.
3. Move methods to the profile one at a time, starting with whichever recognizer the benchmark
   shows fails most.

Related: [structure.md](structure.md) (current discovery), [generality.md](generality.md),
[symmetry.md](symmetry.md), [capabilities.md](capabilities.md).
