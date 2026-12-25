# 11. Dataset Comparison

There are two different tools for looking across datasets:

| | **Compare** (Analysis menu / Datasets tree **▶ Compare…**) | **Meta-analysis** (Analysis menu) |
|---|---|---|
| Purpose | Put any selected datasets side by side | Combine evidence across **different experiments** |
| Result | One merged table: each dataset's log2FC / padj (or FE / FDR), Status, Found_in | The merged table **plus** combined statistics (`meta_*` columns) |
| Typical use | Several comparisons from one study (24h, 48h, D3 vs Control) | The same question asked in different studies, models or species |
| Sheet name | `Comparison: …` | `Meta-analysis: …` |

Compare never computes combined p-values, so it is always safe to use. Use
Meta-analysis only when the datasets come from different experiments
(Section 11.7).

## 11.1 Opening Compare

Every way of starting a comparison opens the same **Compare Datasets** dialog,
where you choose the datasets, the comparison type and its options:

- **Analysis → Compare Datasets...**
- the **Datasets** panel (Ctrl+1): **Ctrl+click** or **Shift+click** several
 datasets, then click **▶ Compare (N)…** under the tree, or right-click →
 **Compare selected (N)…**. Ctrl/Shift+click only selects; a plain click still
 switches to that dataset's tab.

Datasets you selected in the tree are ticked in advance; otherwise the
current dataset is.

## 11.2 The Compare Datasets dialog

![Compare Datasets dialog](assets/11-compare-dialog@2x.png)
*Statistics comparison of three DE results: genes with |log2FC| ≥ 1 and
padj ≤ 0.05 in any of them.*

1. **Comparison type** — the dataset list shows only the datasets that fit:

 - **Statistics** (DE): genes passing **|log2FC| ≥** and **padj ≤** (filled
 in from the Filter panel, editable here) are merged into one table with
 each dataset's log2FC and padj. Choose **Genes passing in any dataset
 (union)** (default) or **in every dataset (intersection)**. Tick
 **Cross-species harmonization** to match mouse / rat / macaque / marmoset
 genes to human orthologs — the dialog warns when the ticked datasets come
 from different species.

 - **Gene list** (DE): each dataset's values for the genes you enter (one per
 line, or separated by commas / spaces; filled in from the Filter panel's
 gene list if it has one).

 - **GO/KEGG terms** (GO/KEGG results): terms side by side (Section 7).
 Enter term IDs, or leave the box empty to compare every term.

2. Tick **2 or more** datasets (**Select All** / **Clear** help). The status
 line says what is missing; **Compare** is enabled once the choice is
 complete.

3. Click **Compare** — the result opens in a new tab.

The settings are saved with the sheet, so a project reopens it with the same
datasets, thresholds and options (Section 17). The union / intersection and
cross-species choices are remembered for the next comparison in the session.

## 11.3 Comparison Results

![Comparison: Statistics sheet](assets/11-comparison-sheet@2x.png)
*The comparison opens in a new tab and under **Cross-Dataset Results** in the
Datasets tree.*

The Statistics tab includes:

- **gene_id, symbol:** Gene identifiers

- **Status:** **Common** (passes in every dataset) or **Unique (…)** with the
 datasets it passes in

- **Found_in:** in how many datasets it passes, e.g. `2/3`

- **nan** in a dataset's columns: the gene did not pass in that dataset

- **Dataset columns:** For each dataset:

 - Dataset_log2FC - fold change values

 - Dataset_padj - adjusted p-values

## 11.4 Venn Diagram

Visualize overlap between 2-3 datasets:

![Venn diagram](assets/11-venn-diagram@2x.png)
*DEGs of three time points: shared and time-point-specific genes.*

### From Loaded Datasets:

1. Load 2 or 3 datasets

2. Select **Visualization → Venn Diagram**

3. Choose datasets to compare

4. Set statistical filters (optional):

 - Minimum |log2FC|

 - Maximum Padj

5. View overlapping and unique genes in each region

### From Comparison Sheet:

1. Run **Analysis → Compare Datasets** with the *Statistics* type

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

**New to meta-analysis?** [11a. Meta-analysis Step by Step](11a-meta-analysis-step-by-step.md)
explains the terms and goes through an example.

1. Choose the **Level**: *Genes* (lists the loaded DE datasets) or
 *GO/KEGG terms* (lists the loaded GO/KEGG result datasets).
2. Tick 2 or more datasets — ideally **one per experiment**. If you tick several
 comparisons that share an **Experiment ID** (Section 3.13), they count as one
 experiment: pick which comparison represents it under
 **Representative comparison per experiment** (default: the first ticked).
 The others stay in the table for reference but are not combined.
3. Genes: choose which genes are listed (|log2FC| and padj in any dataset;
 default 0 and 1, every gene), *intersection only*, and *cross-species
 harmonization* (mouse/rat/macaque/marmoset → human orthologs). The meta
 statistics and their FDR always use every gene the datasets measured,
 whatever the cutoffs: raising them only shortens the list, and a notice says
 how many significant genes the shorter list leaves out.
 Terms: enter term IDs, or leave empty to list every term with FDR ≤ the
 cutoff in at least one dataset. The meta FDR uses every term of the combined
 lists either way. A term is matched **within its gene set**: for GO results
 with UP / DOWN / TOTAL rows (pipeline `UP_BP` …, in-app `UP` …) the table has
 one row per term and gene set (column `gene_set`), and UP is combined only
 with UP. A GO result without gene sets counts as TOTAL. Use the Filter panel's
 **Gene Set** to keep one gene set. GO results that keep **only significant terms** are
 left out of the combination by default (a term missing from such a list may
 still have been tested, so including it favours terms that happened to be
 significant); tick *Include GO lists that keep only significant terms* to
 override. Their columns stay in the table.
4. Leave **Statistics** as it is, or change the methods (see *Choosing the
 statistics* below).
5. Click **Run Meta-analysis**. A *Meta-analysis: Genes* or *Meta-analysis: GO
 Terms* sheet opens; Meta Volcano (11.6), Dot Plot, Venn, export and
 meta-signature enrichment (Section 6.2) work on it.
6. To keep the result, press **Ctrl+I** on the sheet: it is saved to the
 database with its settings and inputs, and can be recomputed later to check
 that it still comes out the same (Section 3.14).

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

### Choosing the statistics

[Section 11a.6](11a-meta-analysis-step-by-step.md) shows what these options do to real genes.
The defaults are the usual methods and give the same numbers as earlier versions. The
other choices are in the **Statistics** group of the dialog.

| Option | Choose it when |
|---|---|
| **CI and p-value: Hartung–Knapp, modified** | You combine 2–5 studies and report the random-effects result. The normal interval treats the variance between studies as known, so it is too narrow: in simulated data with 3 studies that differ, the "95%" interval held the true value 83% of the time, and the modified Hartung–Knapp interval 97% |
| **CI and p-value: Hartung–Knapp** | As above, less cautious (93% in the same simulation). With 2 or 3 studies whose values agree by chance it can give a very small p-value; the modified version prevents that |
| **Random effects: REML** | You want the estimator that most current guidelines recommend. With few studies the difference from DerSimonian–Laird is usually small |
| **Add the 95% prediction interval** | You ask what a new, similar study would find. It needs 3 or more studies, and with 3 it is very wide |
| **Stouffer: Weight by sample size** | The studies differ much in size. A study with 20 samples per group then counts more than one with 3 |

**Do not use Hartung–Knapp to search for genes when you have 2 or 3 studies.** Few genes,
or none, then pass the random-effects FDR (in the demo data, 0 instead of 237). Find genes
with the Stouffer FDR, which the random-effects options do not change, and use
Hartung–Knapp for the interval of a gene you report.

**Where the sample sizes come from.** When you choose *Weight by sample size*, the dialog
lists the combined studies with their number of case and control samples. They are filled in
from the database (**Samples** in Edit Metadata or Bulk Edit, or the sample lists of a
pipeline manifest), and you can type them here. If one study has none, all studies get the
same weight and a message says so. The weight is √n, where n is the effective sample size
4 / (1/case + 1/control): 3 against 30 samples counts as about 11, not 33.

**Results without a standard error.** limma tables usually have a `t` or `stat` column but no
standard error. It is then calculated as log2FC / statistic, and a message names those
datasets. A statistic that is always positive (F or likelihood ratio) is not used.

The table's `meta_method` column names the methods if they are not the defaults. A saved
result keeps its options and sample sizes, so **Recompute from Recipe** uses the same ones.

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
| `meta_pi_low`/`meta_pi_high` | 95% prediction interval, if you asked for it |
| `meta_method` | The methods, if they are not the defaults |
| `meta_loo_max_delta`, `meta_loo_dataset` | 3+ experiments: the largest change of the pooled log2FC when one experiment is left out, and which one — a large value means one experiment drives the result |
| `<dataset>_log2FC`, `<dataset>_padj`, `<dataset>_lfcSE` | That dataset's own values for the gene, whether or not it passed the cutoffs; blank when the dataset did not measure the gene (or it has no 1:1 human ortholog). `lfcSE` only for datasets that have one |

A hit found in 2 of 5 experiments is weaker evidence than one found in 5 of 5,
and a `discordant` hit that is still Stouffer-significant is driven by the
experiments that agree — check the per-dataset columns, or the gene's forest
plot (below).

### Forest plot of one gene

With a *Meta-analysis: Genes* sheet active, select a row and choose
**Visualization → 🧩 Cross-Dataset Comparison → 🌲 Forest Plot of a Gene
(Meta-analysis sheet)**. Each dataset gets a square at its log2FC with its 95%
confidence interval (from `lfcSE`; the bigger the square, the more weight the
dataset has), and the pooled random-effects estimate is the red diamond at the
bottom. The title gives the Stouffer and random-effects FDR, I², `found in`
and the direction. If the result has a prediction interval, it is the pale red line
below the diamond.

- Change the gene in the **Gene** box (listed by Stouffer FDR, most significant
 first; type to search). Without a selected row the most significant gene opens.
- Comparisons that share an experiment but were not the one combined are grey
 and marked *not combined*; a dataset that did not measure the gene is marked
 *not measured*. Datasets without `lfcSE` get a square without an interval.
- Squares on both sides of 0, or a diamond that crosses 0 while the Stouffer
 FDR is small, mean the experiments disagree: report the gene as strong in some
 studies, not as a shared change.
- **Export Data** saves the plotted values; the figure bundle redraws it
 (change `gene` in its plot parameters for another gene).

**Changed in this version:** GO terms are matched within their gene set (an
earlier version used the first row of each term ID, whichever gene set it was);
the meta FDR is computed over every measured gene or term, not only over the listed rows (which made it too small, and left
out genes that change moderately in every experiment); the cutoffs default to
0 and 1, so every gene is listed; and each dataset's columns show its own
values for every listed gene. A result saved earlier gives different FDRs and
filled-in dataset columns when recomputed (Section 3.14); its p-values and
effects stay the same.

Earlier: significance defaults to `meta_fdr_stouffer` instead of
`meta_fdr_fisher` (Meta Volcano, meta-signature enrichment, CLI / AI-agent
counts); comparisons sharing an Experiment ID count once; and significant-only
GO lists are left out of term meta-analysis by default.

The same analysis is available from the command line (`meta genes` /
`meta terms`, Section 19) and to AI agents (`meta_genes` / `meta_terms`,
Section 19a).

A worked example across three studies and two species, with the columns read
for real hits, is
[1a.3](01a-use-cases.md#1a3-which-changes-hold-across-studies-and-species-meta-analysis).

## 11.8 Linking Results (Across × Within Experiments)

Meta-analysis answers *"does this gene change the same way across
experiments?"*. Questions *within* one experiment — does the gene change over
the time course, which co-expression module is it in — are answered by that
experiment's own Multi-Group result (LRT / time-series `padj`, or a module
`cluster_id`; Section 15). **Analysis → 🔗 Link Results (across × within
experiments)...** puts these results side by side, one row per gene, so you can
ask both at once — e.g. *"genes down across experiments **and** in module 3 of
our time course"*.

1. Open what you want to link: a **Meta-analysis: Genes** sheet (11.7),
 Multi-Group results (time-series / LRT / co-expression modules), and, if
 useful, DE datasets. Saved meta tables (`meta genes --out`, or an exported
 Meta-analysis sheet) can be loaded as files too.
2. Tick the results to link. Each gets a short **Label** — `meta`, `ts`
 (time-series result), `mod` (module result), `within` (other Multi-Group,
 e.g. LRT), `de` — which you can edit (letters, digits and `_`; start with a
 letter).
3. Optionally write a **Condition**. Columns are named `label.field`; pick
 them from **Insert column…** instead of typing.
4. **Check** shows how many genes match; **Link** opens a
 *Linked: meta, mod (N genes)* sheet. Filter, export, or open
 **GO/KEGG Enrichment** on it — the **Paste Gene List** tab is filled in with
 the sheet's genes (Section 6).

| Result | Fields |
|---|---|
| Meta-analysis: Genes | `fdr` (Stouffer FDR; Fisher for sheets saved before it existed), `effect` (pooled log2FC, else mean log2FC), `dir` (`up`/`down`), `concordant` (True/False), `k` (experiments) |
| Multi-Group | `padj` (changes somewhere in the experiment), `pvalue` and `r2` (time-series results without `padj`, e.g. maSigPro `p_value` / `r_squared`), `module` (the `cluster_id` / `module_id` label, as text), `found` (True for every gene the result lists) |
| DE | `log2fc`, `padj`, `dir` |

Condition examples:

```text
meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3"
meta.fdr < 0.05 and within.padj < 0.05
mod.module in ["3", "5"] and not meta.concordant
within.padj is None          # genes not measured in that experiment
meta.fdr < 0.05 and ts.found # genes the time-series result lists
```

Pipeline time-series and co-expression module results usually list **only the
selected genes** (e.g. maSigPro genes passing its R² cutoff, module genes with
padj ≤ 0.05). For those, *being in the result* is the finding: use
`ts.found` / `not ts.found` rather than a p-value cutoff.

`and` / `or` / `not` (also upper case), `== != < <= > >=`, `in [...]` and
`is None` are allowed; text values go in quotes (module numbers can be written
either way). A comparison with a missing value is false, so a gene absent from
one result never passes a condition on that result. Leave the condition empty
to keep every gene; tick **Only genes present in every selected result** to
drop genes missing from any of them.

Genes are matched by **gene_id** when the results share IDs (Ensembl version
suffixes ignored), otherwise by symbol. When results come from different
species, non-human results are mapped to human orthologs first, as in
meta-analysis; the number of unmapped genes is written to the log (and printed
by the CLI). If one result lists the same gene twice, the first row is used.

For enrichment of a linked selection, the natural background is every gene in
the linked table: link with an empty condition, export the `symbol` column,
and load it with **Background file...**.

Linked sheets are saved in projects and re-created on open (Section 17). The
same linking is available from the command line (`meta link`, Section 19) and
to AI agents (`link_results`, Section 19a).

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)
