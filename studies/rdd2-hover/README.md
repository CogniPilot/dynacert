# RDD2 hover study

This study certifies the CogniPilot RDD2 quadrotor holding hover with DynaCert 1. It uses DynaCert 1's `compose` method only, with no new DynaCert code. The study also explains why the certificate holds only up to 3 % disturbance, not the 10 % the DynaCert 2.0 spec predicted.

## Result

| Disturbance level | \|w_a\| bound (m/s²) | \|w_ω\| bound (rad/s²) | Outcome |
|---|---|---|---|
| 10 % | 0.10 | 0.50 | crash (`math domain error` in DynaCert 1, see [Known issues](#known-issues)) |
| 8 %, 5 %, 4.5 % | | | search infeasible: the compose region runs away |
| 4 % | 0.04 | 0.20 | search closes, exact rounding fails |
| **3 %** | **0.03** | **0.15** | **certified, kernel-checked** |

The levels use Quadrotor3D's scale: 100 % means \|w_a\| ≤ 1 m/s² and \|w_ω\| ≤ 5 rad/s².

These are the proved bounds at 3 %, from `certs/Certs/Rdd2Hover/certificates.json`:

| Output | Certified bound | Monte Carlo worst (1,375 runs) |
|---|---|---|
| e_x, e_y | 0.1009 m, 0.1010 m | about half of each bound |
| e_z | 0.0330 m | |
| qx, qy | 0.0140, 0.0140 | |

Monte Carlo found no violations. The tightness ratio (sampled worst divided by bound) is about 0.53. Lean checks the theorem `Rdd2Hover.ComposeCert.certified`, and its only axioms are `propext`, `Classical.choice` and `Quot.sound`.

`Rdd2HoverMotors`, which adds motor lag and gyroscopic coupling (16 states), is **not** certified. Its search closes, but exact rounding fails at every level down to 1 %. Setting kgyro = 0 doesn't help either, which points at the stiff motor-lag states rather than the disturbance size.

## Why it holds only at 3 %

The controller is a cascade: a position loop commands a tilt, and a tilt loop follows that command.

```
position error ──► desired tilt θ_d ≈ −(1.5 e + 2.2 v)/g ──► tilt loop (kR = 2 1/s) ──► rate loop (20 1/s)
```

- With the tilt treated as instant, the position loop alone has poles at −1.10 ± 0.54i, which is well damped.
- RDD2's `attitudeGain` is 2 1/s (`Vehicles/Rdd2/LogLinearController.mo`). That makes the tilt loop less than twice as fast as the position loop, where the usual rule of thumb is 5–10×. The two loops interact.
- The interaction leaves the slowest closed-loop mode at **−0.53 ± 1.84i, damping ratio 0.28**, in both x and y.
- A lightly damped mode can be pumped by a disturbance that switches sign in time with it. The worst case therefore wanders much further: about 0.17 m in e_x at 10 %, against the spec's 0.047 m.
- `compose` has to find a region that trajectories can't leave. Its estimates of the nonlinear terms only hold while tilt is small inside that region. Larger swings need a larger region, and a larger region makes those estimates worse. At 10 % this never settles, while at 3 % it does.

`python3 poles.py` shows how the slowest mode moves with kR:

| kR (1/s) | Slowest mode | ζ |
|---|---|---|
| 1 | −0.11 ± 1.42i | 0.07 |
| **2 (RDD2)** | **−0.53 ± 1.84i** | **0.28** |
| 3 | −0.94 | 1.00 |
| ≥ 6 | −1.09 | 1.00 |

From kR ≈ 6 upward the slowest mode is −1.09, close to the spec's −1.15. So the spec's sanity simulation may have used a faster tilt loop. That is a guess; how the spec's simulation was set up isn't known.

## Files

In this folder:

| File | What it is |
|---|---|
| `run.sh` | Runs every step below, each one memory-capped |
| `model.py` | Numpy copy of both `.mo` models, used for poles and simulation; it doesn't depend on DynaCert or rumoca |
| `poles.py` | Linearizes at hover and prints the spectrum, the outer-loop-only poles and the kR scan |
| `simulate.py` | Switching-disturbance simulation: random period, phase and sign; 12 s runs; prints the largest \|e\| and \|q\| |
| `scan.py` | Compose search, plus exact rounding with `--round`, at any level, **without Lean** |
| `bin/lake` | Shim that sends every `lake` call DynaCert makes through `lean-capped.sh`, logging time and peak memory to `work/lake-time.log` |
| `lean-capped.sh` | Global Lean lock and memory cap (systemd-run `MemoryMax`, `LEAN_NUM_THREADS=3`) |
| `work/` | Logs and scan copies of the model (gitignored) |

Elsewhere in the repo:

| File | What it is |
|---|---|
| [`examples/aerospace/Rdd2Hover.mo`](../../examples/aerospace/Rdd2Hover.mo) | The model. Its header cites the source file for every number (cognipilot `modelica_models` @ rdd2 5b6b849). The disturbance level is the `bound` in the six `__Dynacert(disturbance(...))` annotations |
| [`examples/aerospace/Rdd2HoverMotors.mo`](../../examples/aerospace/Rdd2HoverMotors.mo) | Adds motor thrust lag (1/60 s) and gyroscopic coupling |
| [`certs/Certs/Rdd2Hover/`](../../certs/Certs/Rdd2Hover/) | The certificate: `certificates.json` (bounds, axioms, source hash), `compose.json` (search data), `ComposeM*.lean` (one module per region piece), `ComposeLink.lean`, `ComposeCert.lean` |
| [`bench/timings.jsonl`](../../bench/timings.jsonl) | One line per DynaCert run (lines 455–461), with phases and timings |

The models and certificates stay where DynaCert expects them: `examples/` is the catalog, and `certs/Certs/` is the Lean package.

## Reproducing

All commands run from this folder. `/usr/bin/python3` must have the rumoca binding, and `dynacert` must be on `PATH` (DynaCert 1, installed from this repo).

```bash
./run.sh poles          # seconds
./run.sh simulate 10    # ~1 min: e_x ≈ 0.17 m
./run.sh simulate 3
./run.sh assess         # compose applies; cut e_x,v_x,qy,q | e_y,v_y,qx,p | e_z,v_z | qz,r
./run.sh scan 10 8 5 4.5 4 3.5 3     # search + rounding per level, about 3 min each
./run.sh certify        # full compose + Lean at the level written in the .mo (3 %), ~22 min
./run.sh validate       # Monte Carlo, 1,375 runs, ~3 min
```

`./run.sh all` runs everything in that order.

### Steps

1. **Model.** `Rdd2Hover.mo` uses Quadrotor3D's structure (states, chart, nonlinearities) with RDD2's numbers. The header says which RDD2 features are left out: sampled integral, acceleration limiter, sampling, quadratic drag, ground contact and moment clipping. The certificate doesn't cover those.
2. **Assess** (`dynacert <model>`). This lists the methods that apply and confirms that compose cuts the model into the four groups above, as for Quadrotor3D.
3. **Find the level** (`scan.py`). A full `compose` run spends about 22 minutes in Lean, so levels are scanned with the search alone. `scan.py` writes a copy of the model with the bounds rewritten into `work/scan/`, then runs DynaCert's compose search and, with `--round`, exact rounding. It prints `LEVEL … CLOSED/FAILED` and `ROUND …`. At 3 % rounding gives e_x 0.10092, matching the certificate.
4. **Certify** (`dynacert <model> compose --solver central`). This runs the search, then exact rational rounding, then writes the Lean modules to `certs/Certs/Rdd2Hover/` and builds them one at a time with `lake`, through the shim. To change the level, edit the six `bound = …` values in the `.mo` file. The certificate records the source hash, so editing the model makes the old one stale.
5. **Validate** (`dynacert <model> montecarlo --T 12`). This runs 1,375 random disturbance scenarios over 12 s in rumoca and compares each run against the bounds.
6. **Explain** (`poles.py`, `simulate.py`). These are independent numpy checks of the dynamics. They don't use DynaCert.

### Machine limits

The machine has 30 GB shared with other users. `run.sh` caps every Python step at 6 GB (`STUDY_MEM`), and `bin/lake` caps every Lean build at 8 GB behind a global lock, so only one Lean build runs at a time. If a capped step is killed for memory, treat that as the result. Don't rerun it uncapped.

## Known issues

- **Crash at 10 %.** DynaCert 1's sector projection hits an indefinite matrix near infeasibility and raises `math domain error` instead of reporting infeasible.
- **Falsification hangs.** `dynacert … falsify` (and the falsify part of `validate`) hangs in `sympy.solve` inside `analysis._eliminate_smooth`. This happens on every quadrotor model, Quadrotor3D included, so `run.sh validate` runs Monte Carlo only.
- **`scan.py` uses DynaCert 1 internals** (`approaches/sector.py`: `_cut`, `_search`, `sector.certify_grow`). It may break if those change.
- **`model.py` is a hand copy of the `.mo` equations.** If a model changes, update it too.

## Possible next steps

- Certify with kR = 4–6. The slowest mode becomes real and faster, which should let a larger level close.
- If the spec's −1.15 and 0.047 m came from different gains, rerun with those.
- Fix the 10 % crash in DynaCert 1 so it reports infeasible.
