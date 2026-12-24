# 14. Multi-Omics Integration

## 14.1 Overview

Multi-Omics Integration combines **RNA-seq DE** results and
 **ATAC-seq DA** results to reveal genes that are both
 transcriptionally and epigenomically regulated.
 For each gene, the analysis asks: is there concordant evidence from both modalities?

## 14.2 Requirements

- At least one **RNA-seq** dataset and one **ATAC-seq** dataset loaded

- Both datasets must share gene identifiers. If both have a `gene_id`
 column with Ensembl IDs, genes are matched by ID first (the version suffix is
 ignored). Genes without a matching ID are matched by name: `symbol` in the
 RNA result, `nearest_gene` in the ATAC result

**Why the ID comes first:** the same gene can have different names in two
 annotation versions (`Ctgf` is now `Ccn2`), so matching by name alone misses
 it. The integrated table shows the name used in the RNA result.

## 14.3 Step-by-Step Workflow

1. Load an RNA-seq DE dataset (e.g., via **File → Open Dataset…**)

2. Load an ATAC-seq DA dataset (e.g., via **File → Open ATAC-seq Dataset…**)

3. Open **Analysis → 🔗 Integrate RNA + ATAC…**

4. In the **Integrate RNA + ATAC** dialog:

 - Select the RNA-seq (DE) dataset and the ATAC-seq dataset. The current
 dataset (or the datasets selected in the Datasets tree) is chosen in advance;
 if no dataset is typed ATAC-seq, the ATAC list shows the other datasets.

 - Choose an **Integration Method** (and the TSS window for *Promoter Only*)

5. Click **Open Workbench…** — this opens the
 **RNA + ATAC Integration Workbench** dialog (it does **not**
 create the result tab yet)

6. In the Workbench, tune the four significance cutoffs
 (RNA padj / RNA |log2FC| / ATAC padj / ATAC |log2FC|) and the
 category style/colors on the left while watching the
 **Quadrant Plot** preview update live on the right — the
 expensive gene–peak join runs only once; re-classifying at a
 new cutoff and redrawing is fast, so you can explore several
 thresholds before committing

7. Click **Apply** in the Workbench to commit the current cutoffs —
 this creates/refreshes the result tab
 *“Multi-Omics: [RNA name] × [ATAC name]”* and closes
 the dialog. Click **Close** instead to discard without creating a tab.

To re-tune cutoffs later, open **Analysis → Integrate RNA + ATAC…** again — the
 datasets, method and the cutoffs you last applied are filled in, and the
 Workbench reopens (a fresh join is computed each time).

## 14.4 Integration Methods

| Method| Description

 | **Nearest Gene**
 | All ATAC peaks whose annotated `nearest_gene` matches
 an RNA-seq gene are grouped and summarised per gene.
 Captures distal enhancers and all regulatory peaks.

 | **Promoter Only**
 | Only peaks with `|distance_to_tss|` within the TSS Window
 (default 2,000 bp) are used.
 Focuses on proximal promoter regulation.

If the ATAC-seq result has no `distance_to_tss` values, or no peak lies within
 the window, Promoter Only cannot be applied. All peaks are then linked by
 nearest gene, and a message tells you so after **Apply**.

## 14.5 Significance Thresholds

8. **RNA padj ≤:** Adjusted p-value cutoff for RNA-seq significance (default 0.05)

9. **RNA |log2FC| ≥:** Fold-change cutoff for RNA-seq (default 1.0)

10. **ATAC padj ≤:** Adjusted p-value cutoff for ATAC-seq (default 0.05)

11. **ATAC |log2FC| ≥:** Fold-change cutoff for ATAC-seq (default 1.0)

A gene is “RNA-significant” if **both** thresholds are met.
 Likewise for ATAC.

## 14.6 Concordance Categories

Each gene is assigned one of seven concordance labels:

| Category| Meaning| Color

 | **Concordant_Both_UP**
 | RNA up *and* ATAC more accessible — epigenomically supported activation
 | #D73027

 | **Concordant_Both_DOWN**
 | RNA down *and* ATAC less accessible — epigenomically supported repression
 | #4575B4

 | **Discordant_RNA_UP_ATAC_DOWN**
 | RNA up but ATAC less accessible — post-transcriptional or indirect regulation
 | #FC8D59

 | **Discordant_RNA_DOWN_ATAC_UP**
 | RNA down but ATAC more accessible — repressor activation or complex regulation
 | #74ADD1

 | **RNA_only**
 | RNA significant, no significant ATAC peaks associated
 | #F46D43

 | **ATAC_only**
 | Significant ATAC peaks but RNA not significantly changed
 | #ABD9E9

 | **Not_significant**
 | Neither RNA nor ATAC is significant
 | #CCCCCC

## 14.7 Integrated Result Columns

12. `symbol` — gene symbol (the gene ID if the gene has no symbol)

13. `rna_log2fc`, `rna_padj`, `rna_base_mean` — RNA-seq stats

14. `peak_count` — number of ATAC peaks associated with this gene

15. `atac_log2fc_mean`, `atac_log2fc_max` — ATAC log2FC summary

16. `atac_padj_min` — most significant ATAC peak p-value

17. `concordance` — one of the 7 concordance categories above

18. `regulatory_status` — human-readable regulatory interpretation

**Filtering by category.** With the integrated tab active, the Filter
panel's **📊 Statistical** tab shows **RNA-ATAC Integration Filtering** with one
**Category** list: *Concordant (up + down)*, *Concordant, both up*,
*Concordant, both down*, *Discordant (both kinds)*, *Discordant, RNA up*
(RNA up, ATAC down), *Discordant, RNA down*, *RNA only*, *ATAC only* and
*Not significant*, each with its gene count. **Apply Filter** opens the genes
of that category as a new tab, which works like any other filtered sheet
(export, copy, Gene List, visualizations). The categories follow the cutoffs
applied in the Workbench; to change them, open the Workbench again.

## 14.8 Visualizations (Multi-Omics only)

When a Multi-Omics integrated tab is active, the following are available
 under the **Visualization → 🔗 RNA-ATAC Integration** submenu
 (formerly labeled “Multi-Omics”):

19. **◈ Quadrant Plot** — RNA log2FC (Y) vs ATAC log2FC (X), colored by concordance

20. **🔥 Concordance Heatmap** — genes × [RNA_log2FC, ATAC_log2FC] with concordance sidebar

21. **📊 Concordance Summary** — bar chart and count/percentage table per concordance category

22. **🌋 Integrated Volcano** — RNA-seq Volcano Plot where each point is:

 - Colored by concordance category (ATAC support)

 - Sized proportionally to the number of nearby ATAC peaks (`peak_count`)

The submenu also has **⚖ DA–DEG Association**, described next.

### Is the overlap more than chance? (DA–DEG Association)

**New to this?** [14a. DA–DEG Association Step by Step](14a-da-deg-association-step-by-step.md)
explains the terms and goes through an example.

The categories count genes, but some DEGs have a changed peak nearby by chance
alone. **Visualization → 🔗 RNA-ATAC Integration → ⚖ DA–DEG Association** tests
whether genes with a differentially accessible (DA) peak are DEGs more often
than other genes. It uses the cutoffs and the linking method of the open sheet,
and needs the DE and ATAC-seq results the sheet was made from to be loaded.

![DA–DEG Association](assets/14-da-deg-association@2x.png)
*Demo data. 64% of the DEGs have a DA peak, against 11% of the other genes.*

**What is compared.** The background is every gene that was tested in the RNA-seq
result and has at least one tested peak. Rows without an adjusted p-value are left
out. A gene counts as "with a DA peak" if any of its peaks passes the ATAC cutoffs.
This differs from the concordance categories, which use the mean log2FC of all
peaks of a gene, so the two counts are not the same.

**How to read the plot**

- An **odds ratio** of 1 means no association. Above 1, genes with a DA peak are
 DEGs more often. The line is the 95% confidence interval.
- The **filled point** is adjusted for the number of peaks per gene. Genes with many
 peaks are more likely to have a DA peak by chance. Use this value. If only the
 hollow (unadjusted) point is above 1, the number of peaks explains the overlap.
- **Opened peak – UP gene** and **Closed peak – DOWN gene** test the two expected
 directions separately.
- **By distance of the peak to the TSS** repeats the test with only the peaks in
 each distance range. It shows how far from the TSS the association reaches.
 FDR is corrected over the ranges.
- **Same direction** is the share of genes significant in both whose chromatin and
 expression change the same way. The left panel gives the share expected by chance.

**Check the notes on the left.** They tell you when the numbers need care:

- The table has only significant peaks or genes. There is no background then, so
 load the table with all tested rows.
- Few significant genes. The confidence intervals are wide.
- The directions are opposite more often than chance. Check that both comparisons
 are the same way round (case vs control) and that no sample labels are swapped.
 If they are right, this is not an error. In a time course, expression can already be
 returning while the chromatin is still changing. ATAC-seq normalization can also
 shift the log2FC of weakly accessible promoters.

An association does not show that a peak regulates the gene: each peak is linked
to its nearest gene, which is not always its target. Neighbouring genes also tend to
change together, so very small p-values look stronger than they are. Compare the
odds ratios rather than the p-values.

**Export Data** saves the numbers (Excel with one sheet per test, or CSV).
*Methods: two-sided Fisher's exact test; Cochran–Mantel–Haenszel test over groups of
genes with similar peak counts for the adjusted values; Benjamini–Hochberg over the
distance ranges.*

### Which transcription factors may drive the change? (TF Activity × Expression)

**Analysis → 🧬 TF Activity × Expression...** puts the activity of each transcription factor,
from chromVAR, motif enrichment or footprints, next to the expression of its gene. It says
whether both agree, only the activity changes, or the factor is not expressed at all.
[14b. TF Activity × Expression Step by Step](14b-tf-activity-step-by-step.md) explains it with
an example.

## 14.9 Export

Use **File → Export Multi-Omics Results…** to save a multi-sheet Excel file:

23. **Integrated_Summary** — all genes

24. **Concordant_UP** — Concordant_Both_UP genes

25. **Concordant_DOWN** — Concordant_Both_DOWN genes

26. **Discordant** — all discordant genes

27. **RNA_only** — RNA-significant without ATAC support

28. **ATAC_only** — ATAC-significant without RNA change

You can open the exported file again with **File → Open Dataset**: it comes
 back as an integrated sheet, so the plots in 14.8 work on it.

From the command line, `cmg-seqviewer-cli integrate` runs the same integration
 (see [Command Line Interface](19-command-line-interface.md)).

## 14.10 Typical Biological Interpretation

29. **Concordant genes** are the highest-confidence candidates for
 direct transcription-factor-driven regulation

30. **RNA_only genes** may be regulated post-transcriptionally or
 by distal enhancers outside the peak window

31. **ATAC_only regions** may indicate pre-poised enhancers or
 pioneer-factor binding without immediate transcription change

## 14.11 Example scenario

1. Load an RNA-seq DE result and an ATAC-seq peak result for the same comparison
   (e.g. `LPS 24h vs Ctrl DE` and `LPS 24h vs Ctrl DA`; shared `symbol`/`nearest_gene`
   identifiers).
2. Open the **Multi-Omics Workbench** and select the two datasets.
3. Keep the default concordance method and thresholds; run the integration.
![Concordance Heatmap](assets/14-multi-omics-concordance@2x.png)

4. Inspect the **Integrated Result Columns** (RNA and ATAC statistics, peak
   count, concordance category) and the *Integrated Volcano* /
   *Concordance Heatmap* visualizations.
5. Export the integrated table — the concordance categories
   (`Concordant_Both_UP`, `RNA_only`, `ATAC_only`, `Discordant_…`, ...) feed
   downstream filtering.

A worked example with the categories read on the demo data is
[1a.5](01a-use-cases.md#1a5-which-expression-changes-have-chromatin-support-rna-atac).

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)
