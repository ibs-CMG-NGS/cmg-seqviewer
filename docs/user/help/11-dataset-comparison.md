# 11. Dataset Comparison

There are two different tools for looking across datasets:

| | **Compare** (Comparison Panel) | **Meta-analysis** (Analysis menu) |
|---|---|---|
| Purpose | Put any selected datasets side by side | Combine evidence across **different experiments** |
| Result | One merged table: each dataset's log2FC / padj (or FE / FDR), Status, Found_in | The merged table **plus** combined statistics (`meta_*` columns) |
| Typical use | Several comparisons from one study (24h, 48h, D3 vs Control) | The same question asked in different studies, models or species |
| Sheet name | `Comparison: …` | `Meta-analysis: …` |

Compare never computes combined p-values, so it is always safe to use. Use
Meta-analysis only when the datasets come from different experiments
(Section 11.7).

## 11.1 Comparison Panel

Located in the left panel below the Filter Panel:

- **Select Datasets:** Choose 2 or more datasets to compare

- **Selection helpers:** "Select All" and "Clear Selection" buttons

- **Comparison Type:**

 - **Gene List Filtering:** Compare gene lists only

 - **Statistics Filtering:** Merge each dataset's log2FC and padj into one
 table (no combined statistics — see the table above)

 - **GO Term Comparison:** Merge GO/KEGG results by term (Section 7)

- **Options (mutually exclusive):**

 - **Show common genes only (intersection):** Genes in ALL datasets

 - **Include unique genes (union):** Genes in ANY dataset (default)

## 11.2 Running Comparisons

1. Load 2 or more datasets

2. Select datasets in the Comparison Panel

3. Choose comparison type

4. Select intersection or union option

5. Click **Start Comparison**

6. Results appear in a new tab:

## 11.3 Comparison Results

The Statistics tab includes:

7. **gene_id, symbol:** Gene identifiers

8. **Status:** Common, Unique_Dataset1, etc.

9. **Found_in:** Comma-separated list of datasets

10. **Dataset columns:** For each dataset:

 - Dataset_log2FC - fold change values

 - Dataset_padj - adjusted p-values

## 11.4 Venn Diagram

Visualize overlap between 2-3 datasets:

### From Loaded Datasets:

1. Load 2 or 3 datasets

2. Select **Visualization → Venn Diagram**

3. Choose datasets to compare

4. Set statistical filters (optional):

 - Minimum |log2FC|

 - Maximum Padj

5. View overlapping and unique genes in each region

### From Comparison Sheet:

1. Run **Analysis →Compare Datasets**

2. Switch to "Comparison: Statistics" tab

3. Select **Visualization →Venn Diagram**

4. The tool automatically detects it's a comparison sheet

5. Apply statistical filters if needed

## 11.5 Dot Plot for Comparisons

Specialized visualization for comparison results:

1. Open a Comparison tab (Statistics or Gene List)

2. Select **Visualization →Dot Plot**

3. View all datasets simultaneously with:

 - Dot size = significance (Padj)

 - Dot color = fold change (log2FC)

 - Optional gene clustering for pattern discovery

## 11.6 Meta Volcano Plot

Visualizes the meta-analysis columns of a **Meta-analysis: Genes** sheet
 (Section 11.7) as a volcano-style plot of overall reproducible signal.

1. Run **Analysis → 🧮 Meta-analysis (across experiments)...** on 2 or more
 datasets so the *"Meta-analysis: Genes"* sheet contains the meta columns
 (`meta_fdr_stouffer`, `meta_log2fc_mean`, `meta_direction`,
 `meta_found_in`, …)

2. With that sheet active, go to **Visualization →
 🧩 Cross-Dataset Comparison → 🌋 Meta Volcano Plot (Meta-analysis sheet)**

3. **X axis:** choose the effect-size source — pooled log2FC
 (random-effects), mean log2FC, or mean log2 fold-enrichment

4. **Y axis:** −log₁₀ of the chosen meta p-value source. The default is
 **Stouffer FDR** (direction-aware); Random-effects FDR, Stouffer, and
 *Fisher (any direction)* are also offered. Sheets saved before this version
 have no Stouffer FDR column and open with Fisher.

5. **meta p ≤** and **|mean log2FC| ≥** thresholds define
 significance; a minimum-datasets-found-in cutoff further requires a gene
 to appear in at least *k* of the compared datasets

6. Genes with a consistent direction across datasets
 (**concordant**) are colored up (red) / down (blue); genes where
 datasets disagree on direction (**discordant**) are shown in orange, and
 non-significant genes in gray — this highlights which hits are reproducible
 versus dataset-specific

7. Hover a point for its gene name and underlying statistics

## 11.7 Meta-analysis (Across Experiments)

**Analysis → 🧮 Meta-analysis (across experiments)...** combines, for each gene
or GO/KEGG term, the evidence from several experiments into one result:
combined p-values (Stouffer and Fisher) and, for genes, a random-effects pooled
log2FC with its confidence interval and heterogeneity (I²).

1. Choose the **Level**: *Genes* (lists the loaded DE datasets) or
 *GO/KEGG terms* (lists the loaded GO/KEGG result datasets).
2. Tick 2 or more datasets — ideally **one per experiment**. If you tick several
 comparisons that share an **Experiment ID** (Section 3.13), they count as one
 experiment: pick which comparison represents it under
 **Representative comparison per experiment** (default: the first ticked).
 The others stay in the table for reference but are not combined.
3. Genes: set which genes enter the table (|log2FC| and padj in any dataset),
 *intersection only*, and *cross-species harmonization* (mouse/rat/macaque/
 marmoset → human orthologs). The meta statistics always use each dataset's
 full table, not only the genes that passed.
 Terms: enter term IDs, or leave empty to use every term with FDR ≤ the cutoff
 in at least one dataset. GO results that keep **only significant terms** are
 left out of the combination by default (a term missing from such a list may
 still have been tested, so including it favours terms that happened to be
 significant); tick *Include GO lists that keep only significant terms* to
 override. Their columns stay in the table.
4. Click **Run Meta-analysis**. A *Meta-analysis: Genes* or *Meta-analysis: GO
 Terms* sheet opens; Meta Volcano (11.6), Dot Plot, Venn, export and
 meta-signature enrichment (Section 6.2) work on it.

### What to combine: experiments, not comparisons

Meta-analysis assumes each dataset is independent evidence. Comparisons that
share control samples — for example *24h vs Control*, *48h vs Control* and
*D3 vs Control* from one study — are **one experiment**, not three. Combining
them makes the meta p-values too small, because any chance variation in the
shared control looks like a signal repeated across datasets.

- **Within one experiment** (time course, several treatments against one
  control): put the comparisons side by side with **Compare** (11.1–11.3), and
  use that experiment's **time-series** or **co-expression module** result
  (a Multi-Group dataset, see Section 15) for statistics — it models all
  samples together, so its p-values can be trusted.
- **Across experiments** (different studies, models, cohorts or species): use
  **Meta-analysis**.

The dialog checks the ticked datasets as you select them:

- Datasets with an **Experiment ID** (Section 3.13) are compared by that ID.
 Two with the same ID show **⚠ Same experiment**.
- Datasets without one are judged from their names: same organism and same
 control label, e.g. `Chronic_24h vs Control` and `Chronic_48h vs Control`,
 show **⚠ Possible shared control**. This guess can miss or over-group
 datasets — filling in Experiment IDs makes the check reliable.

Recorded Experiment IDs decide what is combined; the name guess only warns and
never changes the numbers. If every ticked dataset has the same Experiment ID,
no combined p-values are computed: the result is the same merged table Compare
gives and opens as a *Comparison: Statistics (…, one experiment)* sheet (the
same happens for GO terms when fewer than 2 usable lists remain). For
statistics within one experiment, use its time-series / module result. With only 2 experiments the dialog notes that the result is
preliminary — heterogeneity cannot be estimated reliably; 3 or more are
recommended.

### Reading the meta columns

| Column | Meaning |
|---|---|
| `meta_fdr_stouffer` | **Default significance.** Direction-aware: a gene up in one experiment and down in another does not become significant |
| `meta_pvalue_stouffer` | Stouffer combined p (before FDR) |
| `meta_pvalue_fisher` / `meta_fdr_fisher` | *Any-direction* change: significant even when experiments disagree on direction |
| `meta_log2fc_mean` (`meta_log2fe_mean` for terms) | Mean effect across experiments |
| `meta_direction` | `concordant` if every experiment has the same sign, else `discordant` |
| `meta_found_in` / `meta_n_experiments` | In how many experiments the gene had statistics (e.g. `2/3`) |
| `meta_effect_log2fc`, `meta_ci_low`/`meta_ci_high`, `meta_pvalue_re`, `meta_fdr_re` | Random-effects pooled log2FC, 95% CI, p and FDR (genes with an SE column) |
| `meta_i2` | Heterogeneity between experiments (%) |
| `meta_loo_max_delta`, `meta_loo_dataset` | 3+ experiments: the largest change of the pooled log2FC when one experiment is left out, and which one — a large value means one experiment drives the result |

A hit found in 2 of 5 experiments is weaker evidence than one found in 5 of 5,
and a `discordant` hit that is still Stouffer-significant is driven by the
experiments that agree — check the per-dataset columns.

**Changed in this version:** significance defaults to `meta_fdr_stouffer`
instead of `meta_fdr_fisher` (Meta Volcano, meta-signature enrichment, CLI /
AI-agent counts); comparisons sharing an Experiment ID count once; and
significant-only GO lists are left out of term meta-analysis by default. The
columns that existed before keep their meaning.

The same analysis is available from the command line (`meta genes` /
`meta terms`, Section 19) and to AI agents (`meta_genes` / `meta_terms`,
Section 19a).

---
**See also**: [User Guide](../user-guide.md) · [FAQ](24-faq.md)
