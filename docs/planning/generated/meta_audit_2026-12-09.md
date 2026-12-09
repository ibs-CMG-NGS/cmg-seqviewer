# Meta-analysis readiness audit — 2026-12-09

Datasets: **59**

## Datasets by type

| Type | Count |
|---|---|
| go_analysis | 31 |
| differential_expression | 13 |
| atac_seq | 5 |
| chromvar_diff_tf | 5 |
| multi_group | 4 |
| expression_summary | 1 |

## Metadata field fill rate (all datasets)

| Field | Filled | Rate |
|---|---|---|
| organism | 46 / 59 | 78% |
| experiment_condition | 44 / 59 | 75% |
| tags | 44 / 59 | 75% |
| tissue | 0 / 59 | 0% |
| cell_type | 1 / 59 | 2% |
| timepoint | 0 / 59 | 0% |
| project_name | 0 / 59 | 0% |
| sample_count | 0 / 59 | 0% |
| researcher | 0 / 59 | 0% |
| analysis_date | 0 / 59 | 0% |

## DE datasets

- Count: 13 (loaded 13), total rows 406,762
- Organism: human 4, mouse 9
- Contrast parsed from name/condition: 13 / 13
- Candidate shared-control groups (same organism + control label): 3 groups covering 13 datasets

| Column | Purpose | Present |
|---|---|---|
| `log2fc` | effect size (all methods) | 13 / 13 |
| `pvalue` | raw p (Fisher/Stouffer) | 13 / 13 |
| `adj_pvalue` | fallback p / filtering | 13 / 13 |
| `lfcse` | standard error (random-effects) | 13 / 13 |
| `stat` | Wald statistic | 13 / 13 |
| `base_mean` | expression level | 13 / 13 |

## GO/KEGG result tables

- Count: 31

| Stored terms | Count |
|---|---|
| full | 28 |
| partial | 0 |
| significant_only | 3 |
| unknown | 0 |

`significant_only` tables bias term-level meta-analysis (roadmap P4 #3): absent terms look untested rather than non-significant.
