# Symmetry reduction of vertex LMIs

`lmi` and `switched` search for one storage `P` with an LMI at every vertex of a polytope (the
corners of the uncertain-parameter box, or the modes). When the family has symmetries, such as
identical components or mirror images, most of those LMIs are copies of each other. dynacert
detects the symmetries from the vertex matrices, with no annotation. It then solves the
smaller problem and proves the remaining vertices in Lean by congruence. The reduction is
lossless: the optimal level equals the full problem's. It follows *Symmetry Reduction of LMI
Certificates for Log-Linear Error Dynamics on Lie Groups* (Condie, draft, 2026-11-07).

```bash
dynacert examples/capabilities/CartRingUncertain.mo structure        # [symmetry] finding
dynacert examples/capabilities/CartRingUncertain.mo certify lmi      # reduced (default)
dynacert examples/capabilities/CartRingUncertain.mo certify lmi --no-symmetry
```

## Math

A signed permutation `G` of the states is a symmetry of `ẋ = Aᵢ x + B w`, `|wⱼ| ≤ δⱼ`, if

```
G Aᵢ Gᵀ = A_π(i)  for a permutation π of the vertices,
G B = B G_w        for a signed permutation G_w of the channels with δ_G_w(j) = δ_j,
G x₀ = x₀.
```

For the group `H` these generate:

1. **Commutant.** If `P` is feasible, so is `G P Gᵀ` (congruence), and the LMIs are convex in
   `P`, so the group average is feasible with the same `α, γ` and level. So `P` can be
   restricted to `{P : G P Gᵀ = P}` without loss. Its basis is one matrix per orbit of index
   pairs `(a, b)`, and an orbit that meets itself with opposite signs is zero.
2. **One vertex per orbit.** For an invariant `P`, the LMI at `A_π(i)` is a congruence of the LMI
   at `Aᵢ`. Imposing it at one representative per vertex orbit is enough.
3. **Free directions.** If two representatives differ by `Δ` with `ΔᵀE + EΔ = 0` for every
   commutant element `E`, the parameter along `Δ` cancels from the LMI and the two merge. The
   paper's case is the reference angular velocity on SE_K(3), which cancels for every
   `P = P̂ ⊗ I₃`.
4. **Blocks.** The LMI at a representative commutes with `diag(G, G_w)` for every `G` in the
   vertex's stabilizer. So it is block diagonal in the eigenbasis of a generic symmetric
   element of the algebra they span, and repeated blocks are kept once (search only).

Detection is a base-and-strong-generating-set search over signed permutations. Candidates are
pruned by colour refinement on the vertex matrices, and a partial map is kept only while the
multiset of per-vertex submatrices matches. Any subgroup it finds is still a valid symmetry
group, so a search that stops at its node limit costs speed, not soundness.

## Lean (`Dynacert/Linear/Symmetry.lean`, proved once)

| Declaration | Statement |
|---|---|
| `PSDWitness.congr` | a witness for `M` gives one for `Tᵀ M T` (`L ↦ L T`) |
| `channelLmi_congr` | `A_r S = S (Aᵢ - Δ)`, `ΔᵀP + PΔ = 0`, `B S_w = S B`, `SᵀPS = P`, `S_wᵀ diag γ S_w = diag γ` ⟹ `channelLmi Aᵢ = Tᵀ (channelLmi A_r) T`, `T = diag(S, S_w)` |
| `PSDWitness.ofVertex` | the witness at a representative certifies every vertex in its orbit |
| `free_parameter_cancels` | `Aᵀ = -A`, `AP = PA` ⟹ `AᵀP + PA = 0` |
| `commutes_bracket` | the commutant is closed under brackets of generators |
| `congruence_inverse` | `QᵀQ = 1`, `M' = Q M Qᵀ` ⟹ `M = Qᵀ M' Q` |
| `rot_cross` | `QᵀQ = 1`, `det Q = 1` ⟹ `Q (a × b) = Qa × Qb` (via the cofactor identity `cross_mulVec_cofactor`) |
| `omega_cancels` | `Wᵀ = -W` ⟹ `(I ⊗ W)ᵀ(P̂ ⊗ I₃) + (P̂ ⊗ I₃)(I ⊗ W) = 0` |

`S` need not be orthogonal for `ofVertex`, because congruence by any matrix preserves PSD.
`PolytopicCert` itself is unchanged.

A generated `Cert.lean` keeps an LDLᵀ witness for each representative. Every other vertex gets

```lean
def lmi5 : PSDWitness (channelLmi (As 5) Bm P α γ) :=
  lmi1.ofVertex !![…S…] 0 !![…S_w…]
    (by decide +kernel) (by decide +kernel) (by decide +kernel)
    (by decide +kernel) (by decide +kernel)
```

The side conditions are products of small rational matrices, much cheaper than checking a
witness whose LDLᵀ factors have very large denominators. Python rounds `P`, then projects it
onto the commutant in exact rationals (`Reduction.project`) and sets `γ` constant on channel
orbits. This makes the congruences exact. It re-checks every side condition before emitting
(`symmetry.check_map`). Anything wrong would fail the kernel check, not weaken the claim.

## Results

`CartRingUncertain` (`examples/capabilities/`): four identical PD-held carts in a ring, each
with uncertain friction, 16 corners. The detected group is the dihedral group of order 8.

| | full | reduced |
|---|---|---|
| `P` unknowns | 36 | 9 |
| LMIs solved | 16 | 6 orbits, blocks of size ≤ 9 |
| LMI search | 8.2 s | 4.1 s |
| `lake build` of the certificate | 128 s | 98 s |
| `Cert.lean` | 962 KB | 257 KB |
| invariant level | 0.202011 | 0.202011 |
| `\|xᵢ\|` bound | 0.33912 | 0.33574 |

The bounds differ only through rounding of the box witnesses. The level, which is what the
reduction preserves, is identical. On the synthetic ring of 3 carts (S₃), unknowns drop
21 → 6 and LMIs 8 → 4 (`python/tests/test_symmetry.py`).

`lie`: the PD spacecraft's linear part is `Â ⊗ I₃`, so the storage is now searched as
`P̂ ⊗ I₃`, with 6 unknowns instead of 45. `SpacecraftTracking`'s bound (499/100000) is
unchanged.

## Limits

- Signed permutations only, detected automatically. Continuous groups are available as float
  tools (`commutant_float`, `free_directions`, `so3_on_blocks`). They are used where the
  structure is known (`lie`), because box corners admit only finite symmetries.
- Not used with an initial box (`initialSet`). The box bound `V₀` would need the box to be
  invariant too.
- `channel` (single-vertex) certificates report the symmetry in `structure` but don't use it:
  with one LMI, the only saving would be in `P`.
- Block splitting needs the stabilizer. The group is enumerated up to 2048 elements; above
  that, the stabilizer's generators are used, which still splits but may keep larger blocks.
