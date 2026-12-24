# 14b. TF Activity × Expression Step by Step

This page is for people who have not analysed transcription factors before. It explains the
terms, goes through one analysis on the demo data, and shows how to read and report the
result.

## 14b.1 What question does it answer?

Your treatment changed the expression of hundreds of genes. Behind them there are usually a
few **transcription factors** (TFs), proteins that bind DNA and switch genes on or off. The
question is:

> **Which transcription factors may drive the change?**

RNA-seq alone answers this poorly. Many TFs are not switched on by making more of them. They
are already in the cell and are activated, for example by phosphorylation. NF-κB and IRF3
work like this: their mRNA hardly changes.

ATAC-seq sees the effect of the TF instead: when a TF becomes active, the places where it
binds open up. This tool puts both side by side for every TF.

## 14b.2 The words you will meet

| Word | In plain terms |
|---|---|
| TF | Transcription factor, a protein that binds DNA and regulates genes |
| Motif | The short DNA sequence a TF likes to bind |
| TF activity | How open the peaks with the TF's motif are, compared with other peaks |
| Activity change (delta) | The difference in activity between treated and control. Positive = the motif's peaks opened |
| chromVAR | A program that calculates TF activity from ATAC-seq |
| Motif enrichment | Is a motif found more often in the opened (or closed) peaks than elsewhere? From HOMER or MEME AME |
| Footprint | The small protected gap that a bound TF leaves in the ATAC-seq signal. From TOBIAS |
| TF family | TFs with nearly the same motif, for example STAT1 and STAT2. ATAC-seq cannot tell them apart |
| Target genes | Genes near peaks that contain the TF's motif |

## 14b.3 What do I need?

1. **A DE result** (RNA-seq), with all tested genes and their mean expression.
2. **At least one TF result** of the same comparison, from ATAC-seq. One is enough. Each
 further one adds evidence.

| TF result | File | How to open it |
|---|---|---|
| chromVAR | `*_diff_tf.csv` or a parquet file | **File → Open chromVAR Results...** |
| Motif enrichment | HOMER `knownResults.txt` or AME `ame.tsv`, one for the opened and one for the closed peaks | **File → Open TF Motif Results...** |
| Footprints | TOBIAS `bindetect_results.txt` | **File → Open TF Footprint Results...** |
| Motif sites per peak | A table with `peak_id` and `motif_id` (optional: `tf`, `score`) | Chosen in the dialog, together with the ATAC-seq result |

If you do not know which of these you have, ask the person who ran the ATAC-seq analysis for
the *chromVAR differential result*. It is the best one to start with.

## 14b.4 Run it on the demo data

Load the demo data first ([Get the demo data](01a-use-cases.md#get-the-demo-data)). If you
added it before v1.10, sync the new zip file again: it has one more dataset.

1. In the Database Browser (**Ctrl+B**), load `LPS 24h vs Ctrl DE` and `LPS 24h vs Ctrl
 chromVAR`.
2. Select **Analysis → 🧬 TF Activity × Expression...**.
3. Check that the two datasets are chosen. Leave the other fields at *(none)* and the
 cutoffs as they are.
4. Click **Run**. A sheet *TF activity: LPS 24h vs Ctrl DE* opens with one row per TF, and
 the plot opens on top of it. You can open the plot again with **Visualization → 🔗
 RNA-ATAC Integration → 🧬 TF Activity Plot**.

![Setup](assets/14b-tf-setup@2x.png)
*Two results are enough: expression and chromVAR.*

**You should see:** 118 TFs. For 6 of them activity and expression agree, and for 8 only the
activity changes.

## 14b.5 Read the plot

![TF activity plot](assets/14b-tf-activity@2x.png)
*Each point is a TF. Right: its motif sites opened. Up: more of its mRNA.*

- **To the right**, the TF became more active. **To the left**, less active.
- **Up**, its gene is expressed more. **Down**, less.
- Points **near the horizontal line** changed their activity without a change in expression.
- Move the mouse over a point for the details.

| Colour and name | What it means | Example in the demo |
|---|---|---|
| **Activity and expression agree** (red) | More TF is made and it is active, or the opposite. The simplest explanation | Stat1, Stat2, Irf9, Nfkb1 (up), E2f1 (down) |
| **Activity only** (orange) | The TF is switched on or off without a change in its amount. Common for signalling TFs | Irf3, Rel |
| **Opposite directions** (purple) | More TF but closed sites, or the reverse. The TF may be a repressor, or another family member is responsible | None |
| **Not expressed** (grey ×) | The motif's sites changed, but this TF is not made in your cells. **It cannot be the cause.** Look at its family | Foxa2 |
| **Expression only** (blue) | More or less TF, but no visible effect on its sites | Etv2, Meis2 |
| **No change** | Neither | 99 TFs |

**In one sentence:** in the demo, LPS activates the interferon TFs (STAT1, STAT2, IRF9) and
NF-κB, and reduces the cell-cycle factor E2F1.

## 14b.6 Be careful with the name: look at the family

ATAC-seq sees a **motif**, not a protein. All members of a family have nearly the same
motif, so they all move together. In the demo NFKB1, NFKB2, REL and RELB are all active. That is
one signal, not four independent discoveries.

The column `expressed_family` lists the members of the family which are expressed in your
cells, the highest first. To decide which one it is:

1. Leave out members that are not expressed.
2. Prefer a member whose own expression changes in the same direction.
3. Ask what is known about your cells and your treatment.
4. If you still cannot decide, write the family: "NF-κB motifs", not "NFKB1".

For Foxa2 in the demo, the list shows Foxk1, Foxp1 and others. One of these is the
better candidate.

## 14b.7 More evidence: do the target genes respond?

If a TF drives the change, genes near its opened sites should go up **more than genes near
other opened peaks**. This is an independent check, because it uses the RNA-seq of the target
genes, not of the TF.

It needs a table that says which peak contains which motif. For the demo, download
[seqviewer-demo-motif-sites.parquet](https://ibs-cmg-ngs.github.io/cmg-seqviewer/assets/seqviewer-demo-motif-sites.parquet).

1. Also load `LPS 24h vs Ctrl DA` (the ATAC-seq result).
2. Open **Analysis → 🧬 TF Activity × Expression...** again. Choose this dataset under
 **ATAC-seq (for target genes)**.
3. Click **Browse…** next to **Motif site table** and select the downloaded file.
4. Click **Run**. The sheet now also has the `opened_target_…` and `closed_target_…` columns.

| Column | Meaning | STAT1 in the demo |
|---|---|---|
| `opened_targets` | Genes near opened peaks with the motif | 15 |
| `opened_target_effect` | How much more they go up than genes near other opened peaks (log2FC) | 1.18 |
| `opened_target_fdr` | Is this more than chance? | 0.002 |

STAT1, STAT2 and E2F1 now have **3** in the column `n_evidence`: activity, expression and target
genes all point the same way. IRF3 and IRF7 gain one as well. For NFKB1 the target genes
give no clear answer (FDR 0.07). That does not rule it out: the test needs many target
genes, and here there are only 17.

## 14b.8 How to choose the TFs to follow

1. Sort by `n_evidence` (the sheet is sorted this way). More kinds of evidence are better than
 one very large value.
2. Leave out *Not expressed*.
3. Take one TF per family.
4. Check the size: is the activity change among the largest, and is the TF well expressed
 (`rna_base_mean`)?
5. Take the two or three best to an experiment. **This analysis suggests candidates. It does
 not prove that a TF causes the change.** For that you need, for example, a knock-down or
 ChIP-seq.

## 14b.9 If a message says the result is only a ranking

> *No TF can be significant in this chromVAR result …*

Some pipelines compare the TF activity with a rank test. With 3 against 3 samples, the
smallest p-value such a test can give is 0.08 to 0.1, **even if the groups are completely
different**. So every TF looks "not significant", whatever the data.

The app notices this and takes the 10% of motifs with the largest change instead. You can use
that list to choose candidates, but do not call them significant. Ask the person who ran
the analysis to test the chromVAR deviations with **limma**, which works with few samples.

## 14b.10 How to write it up

Adapt this example to your results and settings:

> TF activity was estimated from ATAC-seq with chromVAR (JASPAR motifs) and compared between
> groups (adjusted p ≤ 0.05). It was combined with the differential expression of the TF genes
> (adjusted p ≤ 0.05, |log2FC| ≥ 0.5); TFs with a mean normalized expression below 10 were
> considered not expressed. Target genes were tested by comparing the expression changes of
> genes near opened peaks with and without the motif (Wilcoxon rank-sum test stratified by
> the number of changed peaks per gene, Benjamini–Hochberg correction), with the best 10% of
> sites of each motif. The analysis was done with CMG-SeqViewer (version …).

In the results: *"STAT1 and STAT2 motifs gained accessibility, both genes were induced, and
genes near their opened sites increased more than genes near other opened peaks."*

## 14b.11 If something looks wrong

| What you see | Likely reason | What to do |
|---|---|---|
| The menu item is grey | No DE result, or no TF result is loaded | Hold the mouse over it to see what is missing |
| *No motif name could be matched to a TF gene* | The chromVAR file has only IDs such as `MA0137.3` | Put `tf_variability.csv` from the same run next to the file and open it again |
| Almost all TFs are *Not expressed* | The RNA table was filtered, or the expression unit is different | Use the full DE table; lower **Expressed if mean expression** |
| Nothing is active | The change is small, or the cutoff is strict | Read the message in the window. Look at the chromVAR plot (Section 13.8) |
| *motifs name no gene* | Fusion or unknown motifs in the database | Normal for a few |
| All members of a family are active | They share the motif | See 14b.6 |
| The target columns are empty | Fewer than 10 target genes | Normal for small results. Raise **Best sites of each motif** |

---
**See also**: [14. Multi-Omics Integration](14-multi-omics-integration.md) · [14a. DA–DEG Association](14a-da-deg-association-step-by-step.md) · [13. ATAC-seq Analysis](13-atac-seq-analysis.md) · [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)
