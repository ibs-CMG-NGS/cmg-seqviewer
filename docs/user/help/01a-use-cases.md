# 1a. Use Cases (Worked Examples)

Each case starts from a research question and works through one analysis on the
demo data: which data to use, the settings that matter and why, what the result
shows, and the mistakes to avoid. The reference sections linked from each case
list every option.

| Case | Question | Feature |
|---|---|---|
| [1a.1](01a-use-cases.md#1a1-which-themes-are-in-a-long-go-list-go-term-clustering) | Which themes are in a long GO list? | GO term clustering |
| [1a.2](01a-use-cases.md#1a2-what-do-my-de-genes-do-go-enrichment-in-the-app) | What do my DE genes do, when no GO result came with them? | GO/KEGG enrichment in the app |
| [1a.3](01a-use-cases.md#1a3-which-changes-hold-across-studies-and-species-meta-analysis) | Which changes hold across studies and species? | Meta-analysis, meta-signature enrichment |
| [1a.4](01a-use-cases.md#1a4-what-does-each-time-course-module-do-module-enrichment) | What does each time-course module do? | Module enrichment |
| [1a.5](01a-use-cases.md#1a5-which-expression-changes-have-chromatin-support-rna-atac) | Which expression changes have chromatin support? | RNA + ATAC integration |

## Get the demo data

The demo data is a small dataset collection (1.4 MB) that you add to your
database in one step. Your own datasets are not changed.

Download: [seqviewer-demo-data.zip](https://ibs-cmg-ngs.github.io/cmg-seqviewer/assets/seqviewer-demo-data.zip)

1. Download the zip. You do not need to unzip it.
2. Open the Database Browser (**File → 📚 Database → Browse Pre-loaded
 Datasets...**, **Ctrl+B**) and click **📚 Sync Collection...**.
3. Click **Choose Zip Files...** and select the zip. The preview lists 11
 datasets as **New**.
4. Click **Apply** and confirm.

Load a dataset by selecting its row and clicking **📂 Load Selected
Dataset(s)** (Section 3.2). The demo datasets are tagged `demo`. To remove them
later, type `demo` in the browser's **Search** box, select all rows and click
**🗑️ Delete Selected** (Section 3.12).

| Dataset | What it is | Used in |
|---|---|---|
| `LPS 6h vs Ctrl DE`, `LPS 24h vs Ctrl DE`, `LPS 3d vs Ctrl DE` | Study 1: mouse bone marrow-derived macrophages, an LPS time course against one control group | 1a.3, 1a.5 |
| `LPS 6h vs Ctrl GO+KEGG` (and 24h, 3d) | Study 1: GO/KEGG results as a pipeline delivers them (gene sets `UP_BP`, `DOWN_BP`, `KEGG_UP`, `KEGG_DOWN`) | 1a.1 |
| `LPS time course modules` | Study 1: co-expression modules of the time course (Multi-Group) | 1a.4 |
| `LPS 24h vs Ctrl DA` | Study 1: ATAC-seq of the same samples at 24 h | 1a.5 |
| `LPS 24h vs Ctrl chromVAR` | Study 1: activity change of transcription factor motifs (chromVAR) at 24 h | 14b |
| `Peritoneal LPS 24h vs PBS DE` | Study 2: mouse peritoneal macrophages | 1a.3 |
| `Human MDM LPS 24h vs Unstim DE` | Study 3: human monocyte-derived macrophages | 1a.2, 1a.3 |

> **The data is synthetic.** The genes and GO terms are real, but the values
> are simulated: five gene programs (inflammation, interferon response, cell
> cycle, oxidative metabolism, tissue remodelling) respond to LPS with a
> different strength in each study. The results look like an LPS response on
> purpose; they are not findings. The numbers below are what the demo gives.

## 1a.1 Which themes are in a long GO list? (GO term clustering)

**Question.** The pipeline delivered GO results for *LPS 24h vs Ctrl*. The UP
list has dozens of significant terms, and many of them are about the same
genes. Which distinct biological themes are in it?

**Data.** `LPS 24h vs Ctrl GO+KEGG`.

**Steps**

1. Load `LPS 24h vs Ctrl GO+KEGG`.
2. In the Filter panel set **FDR ≤ 0.05** and **Gene Set: UP_BP**, then click
 **🔍 Apply Filter**. The filtered tab has 49 terms. Cluster one gene set at a
 time: up and down terms come from different gene lists, and clustering them
 together mixes the two.
3. Select **Analysis → 🧬 Cluster GO Terms...**, keep **Cut by: Similarity
 threshold** at **0.70** and click **▶ Run Clustering**.
4. Read the two lines above the tabs: `threshold 0.70 → 9 clusters, 23
 singletons` and the **Threshold sweep**: `0.4: 8c/8s 0.5: 6c/12s 0.6: 8c/16s
 0.7: 9c/23s 0.8: 4c/40s`. Almost half of the terms are singletons at 0.7: the
 terms of one theme share only part of their genes.
5. Lower **Similarity** to **0.40**. The result updates at once, without a new
 run: 8 clusters, 8 singletons. Check in the **Clustered Terms** tab that each
 cluster is one theme.
6. Click **Apply**. A *Clustered* tab opens with a `cluster_id` column.
7. Select **Visualization → 🧬 GO/KEGG Enrichment → 🔵 Cluster Dot Plot** and
 untick **Include singletons (as size-1)**.

![Cluster Dot Plot](assets/01a-go-cluster-dot-plot@2x.png)
*The 49 UP_BP terms at similarity 0.4: one row per cluster, named by its
lowest-FDR term; dot size = number of terms in the cluster.*

**How to read it**

- Six clusters are distinct LPS programs: TLR / NF-κB signalling (C004, 7
 terms), response to LPS (C006, 8), the antiviral (type I interferon)
 response (C010, 7), type II interferon and antigen presentation (C011, 5),
 extracellular matrix (C002, 4) and cell migration (C001, 6).
- Two clusters, C012 and C013, are pairs of broad terms (*innate immune
 response* with *immune response*; *regulation of immune response* with
 *immune system process*). They are parents of the programs above, not extra
 findings.
- The 8 singletons share few genes with any other term (*response to
 wounding*, *apoptotic process* …). They can be real, but they are not a theme.
- A row is labelled with the cluster's lowest-FDR term. Name the theme from all
 of its members (**Cluster Detail** tab), not from the label alone: C010 is
 labelled *negative regulation of viral process* but holds the whole antiviral
 response.
- Cluster numbers are labels, not ranks, and can have gaps after you change
 the threshold.

**Choosing the threshold**

- Start at 0.7 and read the sweep. Many singletons at 0.7 (here 23 of 49) mean
 the themes are looser than that. Go down in steps of 0.1 and stop while each
 cluster still describes one theme.
- Read clusters and singletons together. The number of clusters does not
 change steadily (0.4 gives 8, 0.5 gives 6), because a cluster that drops
 below **Min Terms** becomes singletons.
- Too low merges different themes: at 0.1 the two interferon clusters become
 one cluster of 16 terms, and unrelated terms (*response to hypoxia*,
 *response to wounding*) are pulled into clusters.
- For a summary with a fixed number of rows, use **Cut by: Number of clusters
 (k)** instead (Section 5.4).

**Common mistakes**

- Clustering UP, DOWN and KEGG terms together.
- Filtering very strictly first (e.g. FDR < 1e-5) when the result is small. Few
 terms are left, and clustering is what removes the redundancy anyway.
- Reporting the label term as if it were the whole theme.

Reference: [5.4 GO Term Clustering](05-go-kegg-analysis.md#54-go-term-clustering),
[5.5 Visualization](05-go-kegg-analysis.md#55-gokegg-visualization).

## 1a.2 What do my DE genes do? (GO enrichment in the app)

**Question.** A collaborator sent a DE table of human monocyte-derived
macrophages (LPS 24 h vs unstimulated) without any GO results. What are the up-
and down-regulated genes doing?

**Data.** `Human MDM LPS 24h vs Unstim DE` (*Homo sapiens*, Ensembl `ENSG…`
IDs).

**Steps**

1. Load the dataset and select **Analysis → 🧬 GO/KEGG Enrichment Analysis...**.
2. On the **Current DE Dataset** tab keep **|log2FC| ≥ 1.00** and
 **adj_pvalue ≤ 0.05**, and set **Direction: UP + DOWN + TOTAL**. The up and
 down genes are then tested separately as well as together, so a strong up
 response does not hide the down response.
3. **Species** already shows **Human**: it follows the dataset's Organism, or
 its Ensembl IDs.
4. Set **Engine Mode: Local (GOATOOLS)** and leave **Background** *Not set*.
 The local engine tests the DE genes against every gene in the DE table, that
 is, the genes this experiment measured. The online engine (Enrichr) tests
 them against Enrichr's whole gene list instead.
5. Click **Run Analysis**. The first local run downloads the GO annotation
 files from NCBI once, which can take several minutes. After that the engine
 works offline (Section 6.4).
6. The result opens as **Enrichment: Human MDM LPS 24h vs Unstim DE**. In the
 Filter panel choose **Ontology: BP** and **Gene Set: UP**, apply, then select
 **Visualization → 🧬 GO/KEGG Enrichment → ⚫ Dot Plot**.

![Enrichment settings](assets/01a-enrichment-settings@2x.png)
*Settings for 1a.2. The orange line notes that KEGG is analysed online only, so
the local engine skips it.*

![Enrichment dot plot](assets/01a-enrichment-dot-plot@2x.png)
*UP · BP, top 20 terms by FDR.*

**How to read it**

- UP · BP has 445 terms with FDR < 0.05, DOWN · BP 21 (*electron transport
 chain*, *aerobic respiration*), UP · MF 13 (*cytokine receptor binding*,
 *chemokine activity*).
- The top 20 are all broad terms (*immune system process*, *defense
 response*, *response to other organism* …). A broad term contains the genes of
 all its child terms, so it collects the most hits and gets the smallest
 p-value. The specific terms are further down the list. To find them, cluster
 the result (1a.1), which groups each broad term with its specific relatives.
 The dot plot always shows the top terms by FDR; **Sort by** only changes
 their order.
- The colour is -log10(FDR), scaled from the weakest to the strongest term
 shown: the reddest dots are the most significant. To compare two dot plots,
 untick **Auto range** and give both the same range.
- A short DOWN list means fewer genes went down, not that nothing happened.

**Common mistakes**

- Comparing p-values between engines. Online, local and prerank runs use
 different statistics and backgrounds, so compare which themes come up, not the
 numbers (Section 6.1).
- Using the online engine on a tissue-specific DE list. Against Enrichr's
 whole gene list, terms of genes that the cell type simply expresses can look
 enriched; the DE table as background avoids that.
- Expecting KEGG offline. KEGG runs online only; mouse GO always runs locally
 (there is no online mouse GO library).
- Pasting a gene list without a background file. The population is then every
 annotated gene of the organism; load a file of the genes your experiment
 measured (Section 6.3).

Reference: [6.1 End-to-end workflow](06-go-enrichment-analysis.md#61-end-to-end-workflow-example),
[6.3 Engine modes](06-go-enrichment-analysis.md#63-engine-modes-summary),
[6.4 Cache & reproducibility](06-go-enrichment-analysis.md#64-cache-reproducibility).

## 1a.3 Which changes hold across studies and species? (Meta-analysis)

**Question.** Three labs stimulated macrophages with LPS for 24 hours: mouse
bone marrow-derived, mouse peritoneal and human monocyte-derived macrophages.
Which gene changes are reproducible, and which depend on the study?

**Data.** One comparison per independent study: `LPS 24h vs Ctrl DE` (Study
1), `Peritoneal LPS 24h vs PBS DE` (Study 2) and `Human MDM LPS 24h vs Unstim
DE` (Study 3). Do not add *LPS 6h* or *LPS 3d vs Ctrl*: they share their
control samples with *LPS 24h vs Ctrl*, so the three comparisons are one
experiment (Section 11.7).

**Steps**

1. Load the three datasets and select **Analysis → 🧮 Meta-analysis (across
 experiments)...**.
2. Keep **Level: Genes (DE datasets)** and tick the three datasets. The dialog
 confirms `✓ 3 experiments … (from their experiment IDs)`. If you also tick
 *LPS 6h vs Ctrl DE*, the dialog notes that two comparisons share an
 experiment ID, and only the one chosen under **Representative comparison per
 experiment** is combined.
3. Keep **List genes with |log2FC| ≥ 0** and **… and padj ≤ 1** (the
 defaults), so every gene is listed. The meta statistics and their FDR always
 use every measured gene, whatever these cutoffs: raising them only shortens
 the list. With 1 and 0.05, for example, 331 of the 4000 genes are listed, and
 a notice says that 56 significant genes are left out. Those change by about
 0.8 log2FC in every study, so no single study calls them.
4. Tick **Cross-species harmonization (→ human orthologs)**. The mouse genes
 are mapped to their human orthologs, so mouse *Traf1* and human *TRAF1* become
 one row.
5. Leave **Statistics** at its defaults and click **Run Meta-analysis**. The sheet
 **Meta-analysis: Genes (3 datasets)** opens.
6. With the sheet active, select **Visualization → 🧩 Cross-Dataset Comparison
 → 🌋 Meta Volcano Plot (Meta-analysis sheet)**.

![Meta-analysis dialog](assets/01a-meta-analysis-dialog@2x.png)
*Three independent studies, every gene listed, mouse genes mapped to human.*

![Meta Volcano](assets/01a-meta-volcano@2x.png)
*Pooled log2FC (random effects) against the Stouffer FDR. Red and blue: the
same direction in all studies; orange: significant but in different directions.*

**How to read it**

- 327 genes have `meta_fdr_stouffer` < 0.05, and 305 of them are `concordant`
 (the same direction in all three studies). The strongest are inflammatory and
 interferon genes (TRAF1, TRIM21, IL1RN, PSMB9, CMPK2, IL6, STAT1).
- Stouffer takes the direction into account; Fisher does not. In the demo the
 tissue-remodelling genes go up in both mouse studies and down in the human
 one. Only 3 of these 41 genes pass Stouffer, but 23 pass Fisher
 (`meta_fdr_fisher`). A gene that is significant by Fisher but not by Stouffer
 changes in different directions: a study-specific response, not a shared one.
- Look at the heterogeneity. The cell-cycle genes go down strongly in the bone
 marrow-derived macrophages, weakly in the peritoneal ones and hardly at all in
 the human cells. 22 of 43 pass Stouffer, but only 3 pass the random-effects
 FDR (`meta_fdr_re`). Their median `meta_i2` is 66 %, and for most of them
 `meta_loo_dataset` names *LPS 24h vs Ctrl DE*: one study drives the signal.
 Report such genes as strong in one study and weaker elsewhere, not as a shared
 response.
- See it for one gene: select the MKI67 row and choose **Visualization → 🧩
 Cross-Dataset Comparison → 🌲 Forest Plot of a Gene (Meta-analysis sheet)**.
 MKI67 goes down by 3.7 log2FC in *LPS 24h vs Ctrl DE*, barely in the
 peritoneal study and slightly up in the human one. Its Stouffer FDR is 0.0002,
 but the pooled interval crosses 0 (random-effects FDR 0.96). STAT1, in
 contrast, goes up in all three studies.
- Three studies are few for a random-effects result. The default interval ignores
 that; **CI and p-value: Hartung–Knapp, modified** takes it into account. In the demo
 the interval of STAT1 then widens from 1.9–5.3 to −0.2–7.4, and the number of genes
 with random-effects FDR < 0.05 falls from 237 to 0. The 327 Stouffer genes stay the
 same. So find genes with the Stouffer FDR, and use Hartung–Knapp for the interval of
 a gene you report ([Section 11a](11a-meta-analysis-step-by-step.md) goes through it).
- `meta_found_in` 2/3 means that one study did not measure the gene, or that
 the gene has no 1:1 human ortholog (637 of the 4000 genes here).

![Forest plot of MKI67](assets/01a-meta-forest@2x.png)
*MKI67: strong in one study, weak or opposite in the others. The pooled
interval (red diamond) crosses 0.*

**What do the shared genes do? (meta-signature enrichment)**

7. With the meta sheet active, select **Analysis → 🧬 GO/KEGG Enrichment
 Analysis...** and switch to the **Meta-analysis: Genes** tab. Keep the meta
 FDR at 0.05, tick **Only meta_direction concordant rows (recommended)** and
 keep **Direction: UP + DOWN + TOTAL**. Species switches to Human, because the
 sheet now holds human genes.
8. Set **Engine Mode: Local (GOATOOLS)** and click **Run Analysis**. The result
 opens as **Enrichment: Meta Comparison**.

Filter the result on Gene Set. The 177 shared up genes (`UP`) give 488 BP
terms with FDR < 0.05, led by the antiviral and defence response (*response to
virus*, *defense response*). The 128 shared down genes (`DOWN`) give 82, led by
respiration (*aerobic electron transport chain*); cell-cycle terms come at
rank 53, a weaker shared signal because the human study lacks that response.
In `TOTAL` (all 305 genes together) the up genes outnumber them and cell cycle
falls to rank 259, which is why the directions are run separately. Without a
background file, the population is every annotated human gene; the dialog
warns about this.

**Common mistakes**

- Combining comparisons that share a control, such as 6h, 24h and 3d against
 the same Ctrl. Fill in Experiment IDs (Section 3.13) so the dialog can tell,
 and use the time course's module or time-series result instead (1a.4).
- Combining two studies only. The heterogeneity cannot be estimated reliably,
 so treat the result as preliminary; the dialog notes this.
- Reading `concordant` as significant. It only means the same sign in every
 study.
- Reading a blank per-study cell as "not changed". It means the study did not
 measure the gene (or the gene has no 1:1 human ortholog); every measured value
 is shown, significant or not.
- Not saving the result. Press **Ctrl+I** on the sheet to save it with its
 settings; **Recompute from Recipe** checks later that it still comes out the
 same (Section 3.14).

Reference: [11.6 Meta Volcano Plot](11-dataset-comparison.md#116-meta-volcano-plot),
[11.7 Meta-analysis](11-dataset-comparison.md#117-meta-analysis-across-experiments),
[6.2 Meta-signature enrichment](06-go-enrichment-analysis.md#62-meta-signature-enrichment-meta-analysis-genes).

## 1a.4 What does each time-course module do? (Module enrichment)

**Question.** Study 1 has LPS 6h, 24h and 3d against one control group. A
co-expression analysis grouped the changing genes into modules. What does each
module do?

**Data.** `LPS time course modules`: a Multi-Group result with `cluster_id` 1–5
(0 = unassigned) and the sample columns of Ctrl, LPS 6h, 24h and 3d. A
meta-analysis is the wrong tool here: the three comparisons share their
control, so they are one experiment. The module result models all samples
together.

**Steps**

1. Load `LPS time course modules` and select **Analysis → 🧬 GO/KEGG
 Enrichment Analysis...**. The dialog opens on the **Multi-Group: Modules**
 tab, with Species Mouse.
2. Choose **Each module**. The table lists each module's size, pattern and top
 genes. Module 0 (unassigned, 15 genes) starts unticked.
3. Keep **Background: All genes in this dataset**. Each module is then tested
 against the genes of the other modules.
4. Click **Run Analysis**. The result opens as **Module Enrichment: LPS time
 course modules**, and the summary line gives the number of terms per module.
5. In the Filter panel choose **Gene Set: Module 2** and **Ontology: BP**,
 apply, then open the **⚫ Dot Plot**.

| Module | Genes | Pattern | Top genes | Top BP term |
|---|---|---|---|---|
| 1 | 44 | high in LPS_6h, low in Ctrl | Cxcl5, Ccl7, Icam1 | regulation of cytokine production |
| 2 | 44 | high in LPS_24h, low in Ctrl | Cmpk2, Ddx60, Herc6 | defense response to virus |
| 3 | 43 | high in Ctrl, low in LPS_24h | Mki67, Bub1, Mcm2 | cell cycle process |
| 4 | 44 | high in Ctrl, low in LPS_3d | Uqcrc1, Cyc1, Ndufa2 | cellular respiration |
| 5 | 41 | high in LPS_3d, low in Ctrl | Loxl2, Tnc, Mrc1 | extracellular matrix organization |

![Module enrichment](assets/01a-module-enrichment@2x.png)
*Module 2 · BP: the antiviral response that peaks at 24 h.*

**How to read it**

- The modules follow the response over time: early inflammation (6 h), the
 interferon response (24 h), a stop of the cell cycle (down at 24 h), less
 respiration (down by 3 d) and matrix remodelling (3 d).
- The summary line reads `1: 387 of 2611 terms FDR ≤ 0.05; 2: 43 of 1108; 3:
 236 of 1154; 4: 120 of 439; 5: 185 of 2290`. Module 2 has the fewest terms,
 but they are specific (*defense response to virus*, *response to virus*,
 *antiviral innate immune response*).
- Because each module is tested against the other modules, the result shows
 what sets a module apart. Terms common to all the genes that respond to LPS do
 not stand out for any one module.

**Common mistakes**

- Running a meta-analysis over 6h, 24h and 3d against the same control
 (Section 11.7).
- Reading the unassigned module (`0` or `grey`) as a module.
- Missing KEGG: with this background the local engine is used, and KEGG runs
 online only.
- Expecting depleted terms. Terms a module has fewer of than the background
 (fold enrichment ≤ 1) are left out.

Reference: [6.5 Module and time-series enrichment](06-go-enrichment-analysis.md#65-module-and-time-series-enrichment-multi-group-modules),
[15. Multi-Group Heatmap](15-multi-group-heatmap.md).

## 1a.5 Which expression changes have chromatin support? (RNA + ATAC)

**Question.** Study 1 also has ATAC-seq at 24 h. Which genes change in
expression and in the accessibility of nearby chromatin, in the same
direction?

**Data.** `LPS 24h vs Ctrl DE` and `LPS 24h vs Ctrl DA` (the same comparison,
peaks annotated with their nearest gene).

**Steps**

1. Load both datasets and select **Analysis → 🔗 Integrate RNA + ATAC...**.
2. Choose `LPS 24h vs Ctrl DE` as the RNA dataset and `LPS 24h vs Ctrl DA` as
 the ATAC dataset, keep **Integration Method: Nearest Gene** and click **Open
 Workbench…**.
3. Keep the cutoffs RNA padj ≤ 0.05, RNA |log2FC| ≥ 1, ATAC padj ≤ 0.05 and ATAC
 |log2FC| ≥ 1. The Quadrant Plot and the counts under the cutoffs update as
 you change them.
4. Click **Apply**. A *Multi-Omics* tab opens with one row per gene and its
 concordance category.
5. To list the concordant genes, open the Filter panel's **📊 Statistical** tab,
 choose **Category: Concordant (up + down) (47)** and click **Apply Filter**.
6. Use the plots under **Visualization → 🔗 RNA-ATAC Integration**, and **File →
 Export Multi-Omics Results (Excel)...** for one sheet per category.

![RNA + ATAC Workbench](assets/01a-rna-atac-workbench@2x.png)
*Workbench for 1a.5. RNA log2FC against the mean ATAC log2FC of each gene's
peaks.*

**How to read it**

- Concordant_Both_UP 27, Concordant_Both_DOWN 20, RNA_only 184, ATAC_only 64,
 no discordant genes, and 3705 not significant.
- The concordant genes are the best candidates for regulation at the
 chromatin level. In the demo, most of the up genes are interferon (10) and
 inflammatory (6) genes; 6 of the 20 down genes are cell-cycle genes.
- RNA_only genes changed in expression, but no nearby peak changed. The cause
 may be regulation after transcription, an element too far away to be assigned
 to the gene, or chromatin that was already open.
- The plot can only show genes with at least one peak. That is why its legend
 has 168 RNA_only genes, while the counts under the cutoffs have 184: the other
 16 have no peak at all.
- ATAC fold changes are often smaller than RNA ones, so ATAC |log2FC| ≥ 1 is
 strict. Try 0.5 in the Workbench and watch the counts.
- Is the overlap more than chance? **⚖ DA–DEG Association** in the same submenu gives
 an adjusted odds ratio of 14.3: 64% of the DEGs have a changed peak, against 11% of
 the other genes ([Section 14a](14a-da-deg-association-step-by-step.md) goes through it).

**Common mistakes**

- Pairing different comparisons (RNA at 24 h with ATAC at 6 h) or different
 samples.
- Forgetting that Nearest Gene assigns every peak to a gene, even a distant
 one. **Promoter Only** (TSS window, default 2,000 bp) is stricter.
- Gene names that do not match. Without Ensembl IDs in both tables, the ATAC
 `nearest_gene` must use the same symbols as the RNA table (same species and annotation).
- Enriching the concordant genes without a background. Filter the sheet to
 *Concordant, both up* (step 5) or use the export's *Concordant_UP* sheet,
 paste the symbols into the enrichment dialog's **Paste Gene List** tab, and
 load a background file with the genes of the RNA table.

Reference: [14.3 Step-by-Step Workflow](14-multi-omics-integration.md#143-step-by-step-workflow),
[14.6 Concordance Categories](14-multi-omics-integration.md#146-concordance-categories),
[14.10 Typical Biological Interpretation](14-multi-omics-integration.md#1410-typical-biological-interpretation).

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md) · [5. GO/KEGG Analysis](05-go-kegg-analysis.md) · [11. Dataset Comparison](11-dataset-comparison.md)
