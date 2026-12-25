# 14a. DA–DEG Association Step by Step

This page is for people who have not compared RNA-seq and ATAC-seq results before. It
explains the terms, goes through one analysis on the demo data, and shows how to read and
report the result. [Section 14](14-multi-omics-integration.md) is the full reference.

## 14a.1 What question does it answer?

You treated cells and measured two things: which genes change in expression (RNA-seq) and
where the chromatin opens or closes (ATAC-seq). You found DEGs that have a changed peak
nearby, and it is tempting to say "the chromatin change explains the expression change".

But if thousands of peaks change, many genes have a changed peak nearby **by chance
alone**. The question is therefore:

> Do DEGs have a changed peak nearby **more often than the other genes**?

If yes, the two data sets support each other. If no, a list of "DEGs with a changed peak"
means little, however long it is.

## 14a.2 The words you will meet

| Word | In plain terms |
|---|---|
| DEG | A gene whose expression changes significantly (here: padj ≤ 0.05 and \|log2FC\| ≥ 1) |
| Peak | A stretch of open chromatin, often a promoter or an enhancer |
| DA peak | A peak that opens or closes significantly (DA = differentially accessible) |
| TSS | Transcription start site, where a gene begins. The distance of a peak to it tells whether the peak is at the promoter (below about 1 kb) or further away |
| Nearest gene | Each peak is linked to the gene whose TSS is closest |
| Background | All genes that *could* have been found: tested in the RNA-seq and with at least one tested peak |
| Odds ratio | How much more often DEGs have a DA peak than other genes. 1 = no difference, 2 = twice the odds |
| 95% confidence interval | The range of odds ratios that fit the data. If it includes 1, "no association" also fits |
| FDR | The p-value corrected for doing several tests, here one per distance range |

## 14a.3 Before you start: check the data

1. **The same comparison in both.** RNA and ATAC must compare the same conditions at the same
 time, both as *treated vs control*.
2. **All tested genes and all tested peaks.** This is the most common mistake. A table with
 only the significant rows has no background, and the test is not possible. The ATAC
 table should have tens of thousands of peaks, most of them not significant.
3. **The columns.** RNA: gene, log2FC, adjusted p-value. ATAC: log2FC, adjusted p-value, the
 nearest gene, and the distance to the TSS (without it there is no result by distance).
4. **Gene IDs.** If both tables have Ensembl gene IDs, genes are matched by ID.
 Otherwise the gene names must be from the same species and a similar annotation version.

## 14a.4 Run it on the demo data

Load the demo data first ([Get the demo data](01a-use-cases.md#get-the-demo-data)).

1. In the Database Browser (**Ctrl+B**), load `LPS 24h vs Ctrl DE` (RNA-seq) and `LPS 24h vs
 Ctrl DA` (ATAC-seq).
2. Select **Analysis → 🔗 Integrate RNA + ATAC...**. Check that the DE result is chosen as
 *RNA-seq (DE)* and the DA result as *ATAC-seq*. Keep the method **Nearest Gene** and click
 **Open Workbench…**.
3. Keep the four cutoffs (padj ≤ 0.05 and |log2FC| ≥ 1 for both) and click **Apply**. A
 *Multi-Omics* tab opens with one row per gene.
4. With this tab open, select **Visualization → 🔗 RNA-ATAC Integration → ⚖ DA–DEG
 Association**. If it is grey, hold the mouse over it: the tooltip says what is missing.

![DA–DEG Association on the demo data](assets/14-da-deg-association@2x.png)
*The result on the demo data. Left: the result in sentences. Right: one row per test.*

**You should see:** 3,535 background genes, 215 DEGs, and an adjusted odds ratio of 14.33.

## 14a.5 Where the numbers come from

The first row, *Any change*, sorts the 3,535 background genes into four groups:

| | With a DA peak | Without a DA peak | Share with a DA peak |
|---|---|---|---|
| **DEGs** (215) | 138 | 77 | **64%** |
| **Other genes** (3,320) | 370 | 2,950 | **11%** |

The odds are 138 to 77 for DEGs (1.79) and 370 to 2,950 for the other genes (0.125). Their
ratio is about **14**. That is the odds ratio, the hollow point in the plot.

**Why is there a second, filled point?** Some genes have 20 peaks nearby and some have one.
A gene with 20 peaks has 20 chances to have a DA peak, whether or not it matters
for the gene. The filled point compares only genes with a similar number of peaks. **Use the
filled point.** In the demo both are about the same, so the number of peaks does not
explain the result.

## 14a.6 Read the plot from top to bottom

1. **Any change** (14.3): DEGs have a DA peak much more often than other genes. The
 interval, 10.3 to 19.9, is far from 1.
2. **Opened peak – UP gene** (36) and **Closed peak – DOWN gene** (28): is it also the
 *expected* direction? Yes, for both, and more clearly than for any change.
3. **By distance of the peak to the TSS**: the same test with only the peaks in each
 range. The association is strongest within 1 kb, at the promoter (21), and still clear
 at 20–100 kb (7.5). So distant peaks also carry information here, and looking only at
 promoters would lose part of it.
4. **Same direction** (right side, and *Direction* on the left): 100% of the 138 genes that
 are significant in both agree. By chance it would be 53%.

**In one sentence:** in the demo, expression and chromatin change together, in the same
direction, and most strongly at promoters.

The demo data was made to show a clear result. **Real data gives much smaller numbers.** An
adjusted odds ratio between 1.5 and 3 is already a common and useful finding.

## 14a.7 What does my result mean?

| What you see | What it means | What to do |
|---|---|---|
| Adjusted odds ratio above 1, interval does not include 1 | DEGs have changed chromatin nearby more often than chance | Go on to the genes (14a.8) |
| Interval includes 1 | No evidence for an association. It may be absent, or there are too few DEGs or DA peaks | Do not claim a link. Check how many DEGs and DA peaks there are |
| Hollow point above 1, filled point near 1 | The overlap comes from genes with many peaks | Do not claim a link |
| Only the 0–1 kb range is above 1 | The link is at promoters | Use **Promoter Only** as the integration method |
| Far ranges are above 1, promoters are not | Enhancers may play the main part | Look at the distant peaks of the DEGs, for example in IGV |
| *Any change* is above 1, but the two direction rows are not | Chromatin changes near DEGs, but not in the expected direction | See the next row |
| Few genes in the same direction | A comparison may be the wrong way round, or samples swapped. It can also be real, because expression and chromatin may change at different times | Check the comparison and the sample labels first. Then compare other time points |

**What it does not show.** An association does not prove that a peak controls its gene. The
nearest gene is not always the target, and both changes can have a common cause.

## 14a.8 From the test to the genes

The test says *whether* there is a link. To see *which* genes:

1. Go back to the *Multi-Omics* tab. In the Filter panel's **📊 Statistical** tab choose
 **Category: Concordant (up + down)** and click **Apply Filter**.
2. A tab with 47 genes opens. They are the best candidates for regulation through chromatin.

**Why 47, and not 138?** The category looks at the *average* change of all peaks of a gene,
which must pass the cutoff. The test asks if *at least one* peak changes. A gene with one
strongly changed peak and five unchanged ones counts in the test, but not in the category.

3. Look at single genes with the **Quadrant Plot**, or right-click a peak in the ATAC-seq
 sheet to open it in IGV (Section 18).

## 14a.9 Do the cutoffs matter?

Yes. ATAC-seq changes are often smaller than expression changes, so |log2FC| ≥ 1 can be
too strict for ATAC. To try another cutoff, open **Analysis → 🔗 Integrate RNA + ATAC...**
again, change **ATAC |log2FC|** in the Workbench, click **Apply**, and open the association
for the new tab.

In the demo, 0.5 instead of 1 gives an adjusted odds ratio of 5.9 instead of 14.3. More
genes have a DA peak (1,408 instead of 508), many of them weak ones. The number is smaller,
but the conclusion is the same. That is what you want to see: **a result that depends on one
particular cutoff is not reliable.** Choose the cutoffs for a good reason, not for the
largest odds ratio, and report them.

## 14a.10 Save and report

- **Export Data** saves all numbers. The Excel file has the tests, the direction, the
 distances, and a *Settings* sheet with the cutoffs.
- **Save Figure** saves the plot; **Pin to Tab** keeps it in the main window.

Adapt this example to your numbers and settings:

> Peaks were linked to the gene with the nearest TSS. The background was all genes tested in
> the RNA-seq with at least one tested peak (n = …). The association between differentially
> accessible peaks (FDR ≤ 0.05, |log2FC| ≥ 1) and differentially expressed genes (same
> cutoffs) was tested with the Cochran–Mantel–Haenszel test, stratified by the number of peaks
> per gene, and is given as the common odds ratio with its 95% confidence interval. Tests for
> distance ranges were corrected with the Benjamini–Hochberg method. The analysis was done
> with CMG-SeqViewer (version …).

In the results: *"DEGs had a differentially accessible peak more often than other genes (64%
vs 11%; odds ratio 14.3, 95% CI 10.3–19.9)."*

## 14a.11 If something looks wrong

| What you see | Likely reason | What to do |
|---|---|---|
| The menu item is grey | The open tab is not a *Multi-Omics* tab, or its RNA and ATAC results are not loaded (for example after opening an exported file) | Load both results and run **Integrate RNA + ATAC** again |
| *seems to hold only significant peaks* | The ATAC table was filtered before | Ask for the table of all tested peaks |
| *not computed* in a row | A group is empty, for example no DEG has a DA peak at that distance | Nothing to test there. If all rows say so, check the cutoffs |
| *Few significant genes* | Fewer than 10 DEGs or genes with a DA peak | The odds ratio is uncertain. Look at the width of the interval |
| *peaks have no adjusted p-value* | DESeq2 leaves out peaks with low counts | Normal for a part of the peaks. If most are missing, tell the person who ran the analysis |
| No distance rows | The ATAC table has no `distance_to_tss` | Annotate the peaks (HOMER, ChIPseeker) |
| *no gene in common* | Different species or gene names | Check `nearest_gene` and `symbol` in both tables |

---
**See also**: [14. Multi-Omics Integration](14-multi-omics-integration.md) · [1a.5 Use case](01a-use-cases.md) · [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)
