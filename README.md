# Rural Bus–Drone Bidirectional Coordination: Code and Data

Replication package for:

> **"Heterogeneous-Drone Bidirectional Pickup-and-Delivery Coordination with Fixed-Schedule Rural Buses"**
> *Journal of the Operational Research Society (JORS)*, submitted 2026.

All experiments reported in the paper can be reproduced from the materials in this repository using the steps below.

---

## Repository layout

```
.
├── README.md                   ← this file
│
├── — Instance data —
├── data_xs8/                   ← XS8 (8 customers): structural validation
│   │                              Coordinates are from a relative reference frame
│   │                              (not real WGS84); this is intentional — XS8 is
│   │                              used only for model correctness and cross-
│   │                              validation, not for geographic analysis.
├── data_s30/                   ← S30 (30 customers): pointwise validation
├── data_m50/                   ← M50 (50 customers): main benchmark
├── data_m75/                   ← M75 (75 customers): exact-solver boundary
├── data_l100/                  ← L100 (100 customers): large-scale comparison
├── data_l150/                  ← L150 (150 customers): scalability check
├── data_case/                  ← Shuyang case (18 customers, WGS84 coords)
│
├── — Variant instances (Section 5, capacity-fidelity ablations) —
├── data_cargo_tight/           ← Q̄ = 25 kg stress variant
├── data_cargo_ms/              ← multi-section Q̄ = 18 kg stress variant
├── data_slot_tight/            ← H̄ = 1 drone-slot stress variant
├── data_sparse/                ← sparse long-range light-load variant (K1 value)
├── data_dispersed/             ← high-dispersion boundary variant
│
├── — Multi-instance replication sets (Fig. 5 robustness) —
├── data_s30_m0/ … data_s30_m4/
├── data_m50_m0/ … data_m50_m4/
├── data_l100_m0/ … data_l100_m4/
│
├── — Result JSON files —
├── data_xs8/xs8_v4_result.json
├── data_s30/compare_exact_result.json
├── data_s30/abgroup_result.json
├── data_m50/compare_exact_result.json
├── data_m50/moead_fixopt_result.json
├── data_m50/abgroup_result.json
├── data_m50/cgroup_result.json
├── data_l100/moead_fixopt_result.json
├── data_l100/abgroup_result.json
├── data_l100/cgroup_result.json
├── data_l100/gurobi_boundary_result.json
├── data_l150/moead_fixopt_result.json
├── data_case/case_v4_result.json
├── data_case/ablation_M_result.json
├── data_case/sensitivity_T_result.json
├── data_s30_multi_result.json  ← pooled multi-instance result (S30)
├── data_m50_multi_result.json  ← pooled multi-instance result (M50)
├── data_l100_multi_result.json ← pooled multi-instance result (L100)
│
├── — Core solver and algorithm —
├── solve_core.py               ← exact ε-constraint Gurobi solver (XS8/S30/M50/M75)
├── algo_core.py                ← Engine: evaluate(), solve_fixopt(), LP relax, nearK pruning
├── moead_fixopt.py             ← proposed matheuristic (warm-started ε-fix-and-optimise)
├── compare_exact.py            ← pointwise exact vs. matheuristic comparison (Table 2)
│
├── — Baselines and comparison —
├── baselines.py                ← Pareto-ALNS, NSGA-III, SMS-EMOA
├── ab_common.py                ← shared evaluation harness (HV, IGD, Spread, Wilcoxon)
├── run_baselines.py            ← A-group multi-seed driver → abgroup_result.json
├── run_cgroup.py               ← component ablation driver → cgroup_result.json
├── ours.py                     ← proposed method wrapped for A-group comparison
├── ours_ablate.py              ← component variants (greedy repair / small nbhd / cold start)
│
├── — Instance generators —
├── gen_xs8.py                  ← generate data_xs8/
├── gen_scale.py                ← generate data_s30/, data_m50/, data_m75/, data_l100/, data_l150/
├── gen_multi.py                ← generate multi-instance replication sets (_m0…_m4)
├── gen_case_nodes.py           ← build Shuyang node set from flower-hub coordinates
├── gen_case.py                 ← generate data_case/
├── gen_variant.py              ← generate cargo_tight/cargo_ms/slot_tight/sparse/dispersed
├── gen_columns.py              ← enumerate and prune task columns for XS8
├── gen_case_plans.py           ← GIS plan details for Fig. 6
│
├── — Case analysis scripts —
├── solve_case.py               ← solve data_case/ (standalone CLI)
├── ablation_M.py               ← capability-enhancing ablations M4/M6/M7/M8/M9 (Table 4)
├── plan_validate_M.py          ← capacity-fidelity ablations M1/M2/M3 (Section 5.2.2)
├── sensitivity_T.py            ← threshold / parameter sensitivity (Fig. 9)
│
├── — Plotting —
├── plot_xs8.py                 ← Fig. 2: XS8 Pareto front
├── plot_case.py                ← Fig. 3 (case Pareto) + Table 3 (representative plans)
├── plot_case_gis.py            ← Fig. 6: GIS plan map
├── plot_ablation_M.py          ← Fig. 7: capability ablation bar chart
├── plot_ablation_dims.py       ← Fig. 8: capacity-fidelity heat map
├── plot_sensitivity_T.py       ← Fig. 9: threshold analysis panels
├── plot_abgroup.py             ← Fig. 4: scalability + HV/IGD box plots (Table 2)
├── plot_fronts_byscale.py      ← Fig. 5: multi-instance robustness fronts
├── plot_scalability.py         ← Fig. 4 (scale trend panel)
├── plot_cgroup.py              ← component ablation figures (Table 5)
├── plot_style.py               ← shared matplotlib style
├── make_crossscale_table.py    ← generate Table 2 (LaTeX)
│
├── — Verification —
├── solve_v4.py                 ← XS8 V4 exact (structural validation)
├── solve_v3.py                 ← XS8 V3 cross-validation
├── test_fixopt.py              ← unit tests for fix-and-optimise components
├── test_fast_decode.py         ← unit tests for fast decode path
│
└── — Documentation —
    ├── model.md                ← V4 bi-objective MILP formulation (definitive)
    ├── DATA_SPEC.md            ← instance data specification and field definitions
    ├── ALGORITHM_DESIGN.md     ← matheuristic design notes
    ├── EXPERIMENT_MATRIX.md    ← experiment design matrix (all groups E/M/T/A/C)
    ├── ABLATION_M_SUMMARY.md   ← ablation results summary
    └── PROGRESS.md             ← full project progress log
```

---

## Requirements

```
Python  >=3.10
gurobipy  13.x   (Gurobi licence required; academic licences available at gurobi.com)
numpy
scipy
pymoo    >=0.6   (NSGA-III and SMS-EMOA baselines)
matplotlib
openpyxl         (only if regenerating instances from raw xlsx sources)
```

Install non-Gurobi dependencies:

```bash
pip install numpy scipy pymoo matplotlib openpyxl
```

A Gurobi licence is required for all exact-solver runs (`solve_core.py`, `algo_core.py`, `moead_fixopt.py`).
Gurobi Community Edition (2,000-variable limit) is **not** sufficient for M50 and larger instances.

---

## Reproducing the paper results

### Section 4.1 — Structural validation (XS8, Fig. 2)

```bash
python solve_v4.py          # exact ε-constraint front → data_xs8/xs8_v4_result.json
python plot_xs8.py          # → fig_xs8_pareto.pdf
```

Cross-validation with the V3 arc formulation:

```bash
python solve_v3.py
```

### Section 4.2 — Exact-solver boundary (Table 1 timing rows)

```bash
python solve_core.py data_s30
python solve_core.py data_m50
python solve_core.py data_m75
# L100 boundary run (expected to exhaust time limit, proving exact infeasibility)
python solve_core.py data_l100   # → data_l100/gurobi_boundary_result.json
```

### Section 4.3 — Pointwise matheuristic accuracy (Table 2, S30 and M50 rows)

```bash
python compare_exact.py data_s30   # → data_s30/compare_exact_result.json
python compare_exact.py data_m50   # → data_m50/compare_exact_result.json
```

### Section 4.4 — Algorithm comparison (Table 2 full, Fig. 4)

Run the proposed method and three baselines over 11 seeds:

```bash
python run_baselines.py data_s30   # → data_s30/abgroup_result.json
python run_baselines.py data_m50   # → data_m50/abgroup_result.json
python run_baselines.py data_l100  # → data_l100/abgroup_result.json
```

Generate figures:

```bash
python plot_abgroup.py             # → fig_abgroup_scalability.pdf (Fig. 4)
python make_crossscale_table.py    # → crossscale_table.tex (Table 2)
```

Multi-instance robustness check (Fig. 5):

```bash
python run_multi.py                # → data_s30_multi_result.json, data_m50_multi_result.json,
                                   #   data_l100_multi_result.json
python plot_fronts_byscale.py      # → fig3_abgroup_fronts_byscale.pdf (Fig. 5)
```

### Section 4.5 — Component ablation (Table 5)

```bash
python run_cgroup.py data_m50   # → data_m50/cgroup_result.json
python run_cgroup.py data_l100  # → data_l100/cgroup_result.json
python plot_cgroup.py           # → component ablation figures
```

### Section 5.1 — Shuyang case: Pareto frontier and representative plans (Fig. 3, Table 3)

```bash
python solve_case.py data_case  # → data_case/case_v4_result.json
python plot_case.py             # → fig_case_pareto.pdf (Fig. 3)
python plot_case_gis.py         # → fig6_case_gis.pdf  (Fig. 6)
```

### Section 5.2 — Capability-enhancing mechanism ablations (Table 4, Fig. 7)

```bash
python ablation_M.py            # → data_case/ablation_M_result.json
python plot_ablation_M.py       # → fig_ablation_capability.pdf (Fig. 7)
```

### Section 5.2 — Capacity-fidelity ablations (Fig. 8)

```bash
python plan_validate_M.py       # → data_cargo_tight/plan_validate_result.json,
                                 #   data_cargo_ms/..., data_slot_tight/...
python plot_ablation_dims.py    # → fig_ablation_capacity_heat.pdf (Fig. 8)
```

### Section 5.3 — Threshold analysis (Fig. 9)

```bash
python sensitivity_T.py         # → data_case/sensitivity_T_result.json
python plot_sensitivity_T.py    # → Fig_sensitivity_T.pdf (Fig. 9)
```

---

## Instance data format

Each instance directory contains the following JSON files:

| File | Contents |
|------|----------|
| `case_meta.json` | Instance name, seed, scale parameters, normalisation references |
| `case_bus_network.json` | Bus trips: route, direction, stop sequence, directed trip sections, timetable events, residual freight capacity Q̄, drone-slot capacity H̄ |
| `case_customers.json` | Customer nodes: ID, coordinates, downstream parcel demand, upstream parcel and agricultural-product demand, time windows |
| `case_demand.json` | Per-commodity demand vectors and drone-suitable share parameters |
| `case_distance.json` | Pairwise Haversine distances and drone flight times |
| `case_drone_fleet.json` | Drone type parameters: payload, speed, energy model, slot requirement h_k, fleet upper bound |
| `case_cost_params.json` | Cost coefficients: drone operation, auxiliary vehicle, tardiness penalty |
| `case_backup_routes.json` | Auxiliary-vehicle route set (full-coverage subset included) |

The Shuyang case additionally contains:

| File | Contents |
|------|----------|
| `case_nodes.json` | WGS84 node coordinates with confidence grades (A/B/C/D) |
| `case_plans_gis.json` | GIS-ready plan details for representative solutions (Fig. 6) |

The XS8 instance uses legacy naming (`instance_xs8_*.json`) consistent with the original validation run.

---

## Random seed and reproducibility

All instances are generated with seed `20260701`. Demand perturbations, time-window jitter, and location noise use `numpy.random.default_rng(20260701)`. Algorithm comparison runs use seeds `{0, 1, …, 10}` (eleven paired runs per scale). The seed sequence is logged in each `*_result.json` under the `"seeds"` key.

---

## Pre-computed results

All result JSON files are included. To verify or extend results, re-run the scripts above. Key outputs:

| File | Paper reference |
|------|----------------|
| `data_xs8/xs8_v4_result.json` | Fig. 2, §4.1 structural validation |
| `data_m50/compare_exact_result.json` | Table 2 pointwise gap (M50) |
| `data_s30/compare_exact_result.json` | Table 2 pointwise gap (S30) |
| `data_l100/gurobi_boundary_result.json` | §4.2 exact-solver boundary evidence |
| `data_s30/abgroup_result.json` | Table 2 S30 comparison rows |
| `data_m50/abgroup_result.json` | Table 2 M50 comparison rows |
| `data_l100/abgroup_result.json` | Table 2 L100 comparison rows |
| `data_m50/cgroup_result.json` | Table 5 M50 component ablation |
| `data_l100/cgroup_result.json` | Table 5 L100 component ablation |
| `data_case/case_v4_result.json` | Fig. 3, Table 3, §5.1 case frontier |
| `data_case/ablation_M_result.json` | Table 4, Fig. 7 mechanism ablations |
| `data_case/sensitivity_T_result.json` | Fig. 9 threshold analysis |
| `data_s30_multi_result.json` | Fig. 5 multi-instance S30 robustness |
| `data_m50_multi_result.json` | Fig. 5 multi-instance M50 robustness |
| `data_l100_multi_result.json` | Fig. 5 multi-instance L100 robustness |

---

## Figures

Pre-generated figures are included at the repository root:

| File | Paper figure |
|------|-------------|
| `fig_xs8_pareto.pdf` | Fig. 2 — XS8 Pareto front |
| `fig_case_pareto.pdf` | Fig. 3 — Shuyang case Pareto frontier |
| `fig_abgroup_scalability.pdf` | Fig. 4 — HV/IGD scalability comparison |
| `fig3_abgroup_fronts_byscale.pdf` | Fig. 5 — multi-instance robustness |
| `data_case/fig6_case_gis.pdf` | Fig. 6 — GIS plan map |
| `fig_ablation_capability.pdf` | Fig. 7 — capability ablation bar chart |
| `fig_ablation_capacity_heat.pdf` | Fig. 8 — capacity-fidelity heat map |
| `Fig_sensitivity_T.pdf` | Fig. 9 — threshold analysis |

---

## Shuyang data provenance

Bus timetable data (`309`, `102`, `310` routes) was collected from the publicly available Shuyang inter-city bus schedule (`shuyang_bus_routes_timetable_2026-07-01.xlsx`). Stop-level arrival times are derived by uniform speed interpolation between anchor stops; the interpolation procedure is described in `DATA_SPEC.md §1` and `gen_case.py`. Node coordinates use WGS84 geodetic datum sourced from official gazetteers and verified against satellite imagery; confidence grades are recorded in `data_case/case_nodes.json`. The raw xlsx source file is not distributed due to file size; the derived JSON instances and the generation script (`gen_case.py`, `gen_case_nodes.py`) are sufficient to reproduce all results.

---

## Licence

Code: MIT License (see `LICENSE`).
Data: CC BY 4.0. Please cite the paper if you use the instances.

---

## Citation

```bibtex
@article{author2026ruraldrone,
  title   = {Heterogeneous-Drone Bidirectional Pickup-and-Delivery Coordination
             with Fixed-Schedule Rural Buses},
  author  = {[Author names]},
  journal = {Journal of the Operational Research Society},
  year    = {2026},
  doi     = {[Zenodo DOI — see below]}
}
```

Zenodo archive: **[DOI to be assigned upon upload]**
