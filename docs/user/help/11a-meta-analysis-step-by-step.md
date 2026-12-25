# 11a. Meta-analysis Step by Step

This page is for people who have not done a meta-analysis before. It explains the terms,
goes through one analysis on the demo data, and shows how to read and report the result.
[Section 11.7](11-dataset-comparison.md) is the full reference.

## 11a.1 When do I need it?

You have DE results from **two or more separate experiments** that ask the same question,
for example "what does LPS do to macrophages?", from your lab and from public data. You
want to know which genes change in all of them, and by how much.

Comparing the lists of significant genes is not enough. A gene can miss the cutoff in every
study (padj 0.06, 0.08, 0.07) and still be convincing when the studies are taken
together. A meta-analysis adds up the evidence instead of counting lists.

| Your situation | Use |
|---|---|
| Different experiments, same question | **Meta-analysis** (this page) |
| Several time points or treatments of one experiment | **Compare** (Section 11.1), or the experiment's time-series result (Section 15). They share their control samples, so they are not separate evidence |
| One experiment only | No meta-analysis is possible |

## 11a.2 The words you will meet

| Word | In plain terms |
|---|---|
| log2FC | How much the gene changes. 1 = twice as high, −1 = half |
| Standard error (`lfcSE`) | How uncertain one study's log2FC is. Few samples or noisy data give a large one |
| 95% confidence interval (CI) | The range of values that fit the data. If it includes 0, "no change" also fits |
| p-value | How surprising the data would be if the gene did not change at all |
| FDR | The p-value corrected for testing thousands of genes. In a list with FDR < 0.05, at most about 5% of the genes are expected to be false |
| Stouffer | A way to combine p-values that **takes the direction into account**. Up in one study and down in another cancel out |
| Fisher | A way to combine p-values that **ignores the direction** |
| Pooled log2FC | The average change over the studies; precise studies count more |
| Random effects | A method for the pooled log2FC which accepts that the true change is not the same in every study |
| Heterogeneity (I²) | How much the studies disagree beyond chance. 0% = they agree, above 75% = they differ a lot |

**Two different questions.** Keep them apart, because they need different columns:

- *Does the gene change in the same direction across the studies?* Look at
 `meta_fdr_stouffer`.
- *How big is the change, and how sure am I of its size?* Look at the pooled log2FC
 (`meta_effect_log2fc`), its interval and I².

## 11a.3 Before you start: check the data

1. **One comparison per experiment.** If two comparisons share control samples, they are one
 experiment. Give them the same **Experiment ID** (Section 3.13), and the app will count
 them once.
2. **The same direction.** Every comparison must be *treated vs control*, not
 the other way round in one study. Check a gene you know, such as a marker that must go up.
3. **Complete tables.** Use the table with all tested genes, not only the significant ones.
4. **The columns.** Each DE table needs log2FC and p-values. The pooled log2FC also needs a
 standard error (`lfcSE`). For limma results without one, the app calculates it from
 the `t` column and tells you.
5. **Species.** If the studies are from different species, you will tick *Cross-species
 harmonization* in the dialog.

## 11a.4 First run, with the default settings

Load the demo data first ([Get the demo data](01a-use-cases.md#get-the-demo-data)).

1. In the Database Browser (**Ctrl+B**), load `LPS 24h vs Ctrl DE`, `Peritoneal LPS 24h vs
 PBS DE` and `Human MDM LPS 24h vs Unstim DE`. They are three independent studies, two in
 mouse and one in human.
2. Select **Analysis → 🧮 Meta-analysis (across experiments)...**.
3. Keep **Level: Genes (DE datasets)** and tick the three datasets. The green line
 `✓ 3 experiments` confirms that they are separate experiments. An orange warning
 here means that you should check the Experiment IDs before going on.
4. Tick **Cross-species harmonization (→ human orthologs)**.
5. Leave everything else as it is, also the **Statistics** group. Click **Run
 Meta-analysis**.
6. A message says how many mouse genes were mapped to human genes. Click **OK**. The sheet
 *Meta-analysis: Genes (3 datasets)* opens with one row per gene.

**You should see:** 4,000 genes. To list the significant ones, sort by `meta_fdr_stouffer`
(click the column header). 327 genes are below 0.05.

## 11a.5 Read three genes

Select a gene's row and choose **Visualization → 🧩 Cross-Dataset Comparison → 🌲 Forest
Plot of a Gene (Meta-analysis sheet)**. Each blue square is one study, and the line through
it is its interval. The red diamond at the bottom is the pooled result; its width is
the interval.

| Gene | The three studies (log2FC) | Stouffer FDR | I² | What it means |
|---|---|---|---|---|
| **TRIM21** | About the same in all three | < 0.0001 | 0% | A shared response of the same size. The strongest kind of result |
| **STAT1** | 4.1, 1.9, 4.9 | < 0.0001 | 94% | Up everywhere, but not by the same amount. The direction is shared, the size depends on the study |
| **MKI67** | −3.7, −0.6, 0.5 | 0.0002 | 96% | One study drives it. Do **not** report it as a shared response, although its Stouffer FDR is small |

MKI67 shows why the FDR alone is not enough. Three checks find such genes:

- `meta_direction` says `discordant` when the studies disagree on up or down.
- `meta_i2` is high.
- `meta_loo_dataset` names the study whose removal changes the result most, and
 `meta_loo_max_delta` says by how much.

## 11a.6 How sure is the size? The Statistics options

With only a few studies it is hard to know how much studies differ from each other. The
default interval ignores that and is **too narrow**. In a simulation with three
studies that differ, the "95%" interval contained the true value only 83% of the time. The
**Hartung–Knapp** interval corrects this.

Now run the analysis again to see the difference:

1. Open **Analysis → 🧮 Meta-analysis (across experiments)...** again. Tick the same three
 datasets and *Cross-species harmonization*.
2. Under **Statistics**, set **Random effects** to *REML* and **CI and p-value** to
 *Hartung–Knapp, modified (never narrower)*.
3. Click **Run Meta-analysis**, and open the forest plots of TRIM21 and STAT1 again. The
 last line of the title names the methods.

![Forest plot of STAT1 with a Hartung-Knapp interval](assets/11a-forest-stat1@2x.png)
*STAT1 with REML and the modified Hartung–Knapp interval. All three studies are clearly
above 0, but they differ so much that the average is uncertain.*

| Gene | Pooled log2FC | Default interval | Hartung–Knapp interval |
|---|---|---|---|
| TRIM21 | 5.3 | 4.9 to 5.7 | 4.4 to 6.3 |
| STAT1 | 3.6 | 1.9 to 5.3 | −0.2 to 7.4 |
| MKI67 | −1.2 | −3.7 to 1.2 | −6.6 to 4.1 |

**How to understand this.** TRIM21 stays precise, because the studies agree. For STAT1 the
interval now includes 0. That does not mean that STAT1 does not respond: it is up in every
study. It means that three studies this different cannot tell how large the change
is *on average*.

**Watch out:** the number of genes with random-effects FDR (`meta_fdr_re`) < 0.05 falls from
237 to 0. This is normal for three studies. The Stouffer FDR does not change: the same 327
genes. So do not use Hartung–Knapp to search for genes when you have few studies.

## 11a.7 Which settings should I use?

| Number of studies | To find genes | To report the size of the change |
|---|---|---|
| 2 | Stouffer FDR, as a first look only | Give the log2FC of each study. An average of two is not reliable |
| 3–5 | Stouffer FDR, and `concordant` | REML + Hartung–Knapp, modified |
| 6 or more | Stouffer FDR or random-effects FDR | REML + Hartung–Knapp |

**Prediction interval.** Tick *Add the 95% prediction interval* to ask "what would a new
study find?" The confidence interval is about the average; this one is about the next
study, so it is always wider. With three studies it is too wide to be useful (STAT1: −19 to
26). Use it with five or more.

**Weight by sample size.** By default every study counts the same in Stouffer. If one study
has 12 samples per group and the others have 3, it may deserve more weight:

1. In the dialog set **Stouffer** to *Weight by sample size*. A row for each study appears.
2. Type the number of **case** and **control** samples. They are filled in if the
 database knows them. The demo data has none.
3. Run the analysis. If a number is missing, a message says so and all studies get the same
 weight.

To see the effect, type 3 / 3 for both mouse studies and 12 / 12 for the human one (these
numbers are only an exercise). MKI67 is no longer significant (FDR 0.0002 → 0.18), because
the human study, where it hardly changes, now counts more. In all, 303 genes pass
instead of 327.

Decide on the weighting **before** you look at the results. Trying both and keeping the nicer
list is not valid.

## 11a.8 From the table to a conclusion

1. Keep genes with `meta_fdr_stouffer` < 0.05 and `meta_direction` = `concordant`. In the
 demo that is 305 genes.
2. Look at `meta_found_in`. `3/3` is stronger than `2/3`, where one study did not
 measure the gene.
3. For the genes you will write about, open the forest plot and check I² and the
 single studies.
4. To see what the genes do together, run **Analysis → 🧬 GO/KEGG Enrichment Analysis...** on
 the *Meta-analysis: Genes* tab ([1a.3](01a-use-cases.md) shows the steps).
5. Press **Ctrl+I** on the sheet to save the result with its settings. **Recompute from
 Recipe** repeats it later (Section 3.14).

## 11a.9 How to write it up

Adapt this example to your numbers and settings:

> DE results of three independent studies were combined with Stouffer's method on
> direction-aware z-scores, followed by Benjamini–Hochberg correction over all measured
> genes. Genes with FDR < 0.05 and the same direction in all studies were considered shared.
> Pooled log2 fold changes were estimated with a random-effects model (REML) and modified
> Hartung–Knapp 95% confidence intervals. Heterogeneity is given as I². Mouse genes were
> mapped to human one-to-one orthologs. The analysis was done with CMG-SeqViewer (version …).

For a single gene: *"TRIM21 was induced in all three studies (pooled log2FC 5.3, 95% CI
4.4–6.3, I² = 0%)."* For a gene like STAT1, also give the values of the single studies.

The `meta_method` column of the table and **Recompute from Recipe** tell you which settings
were used.

## 11a.10 If something looks wrong

| What you see | Likely reason | What to do |
|---|---|---|
| *⚠ Same experiment*, and no combined p-values | All ticked datasets have one Experiment ID | Choose comparisons from different experiments, or correct the ID if it is wrong |
| No `meta_effect_log2fc` column, or it is empty | Fewer than two studies have a standard error | Load DE tables with `lfcSE`, or with the `t` or `stat` column |
| Almost every gene is `discordant` | One comparison is the other way round (control vs treated), or the gene names do not match | Check a known marker in every study |
| Very few genes in `3/3` | Different species without harmonization, or different gene ID types | Tick *Cross-species harmonization*; check `gene_id` and `symbol` |
| `meta_fdr_re` is about 1 for all genes | Hartung–Knapp with 2 or 3 studies | Normal. Use the Stouffer FDR to find genes |
| A message *Sample Sizes Missing* | A study has no sample numbers | Type them in the dialog, or in **Edit Metadata** |
| Tiny FDRs for thousands of genes | Comparisons with the same control counted as separate experiments | Fill in the Experiment IDs |

---
**See also**: [11.7 Meta-analysis reference](11-dataset-comparison.md) · [1a.3 Use case](01a-use-cases.md) · [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)
