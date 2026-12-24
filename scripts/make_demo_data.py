#!/usr/bin/env python
"""Write the synthetic demo data used by the help's use cases (Help section 1a).

    venv/bin/python scripts/make_demo_data.py                 # the zip in the help assets
    venv/bin/python scripts/make_demo_data.py --zip out.zip
    venv/bin/python scripts/make_demo_data.py --folder out/   # the collection as a folder

The demo is a dataset collection (``collection.json`` + project folders), so
Database Browser → 📚 Sync Collection... imports all of it from the zip in one
step; each project folder can also be imported alone with 📥 Import Folder.

- ``2026-05-abc-mouse-rna``: mouse bone-marrow macrophages, LPS time course:
  DE at 6h, 24h and 3d vs Ctrl, their GO/KEGG results, and the time-course
  modules (Multi-Group).
- ``2026-05-abc-mouse-atac``: ATAC-seq of the same cells, LPS 24h vs Ctrl.
- ``2026-06-def-mouse-rna``: an independent mouse study (peritoneal
  macrophages), LPS 24h vs PBS, DE only.
- ``2026-07-ghi-human-rna``: an independent human study (monocyte-derived
  macrophages), LPS 24h vs Unstim, DE only.

The responding genes are real marker genes of five programs (inflammation,
interferon response, cell cycle, oxidative metabolism, tissue remodeling), so
the app's own GO/KEGG enrichment finds the matching terms. Every number is made
up. The output is the same on every run (seeded); the screenshot script
(scripts/make_screenshots.py) draws its pictures from the same data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
#: peak–motif table for the target-gene part of help 14b (not a dataset: opened in the dialog)
MOTIF_SITES = REPO / "docs" / "user" / "help" / "assets" / "seqviewer-demo-motif-sites.parquet"
DEMO_ZIP = REPO / "docs" / "user" / "help" / "assets" / "seqviewer-demo-data.zip"
ORTHOLOGS = REPO / "data" / "orthologs" / "ortholog_map.csv.gz"

COLLECTION = "SeqViewer Demo Data"
RELEASE = "2026-12-15"          # change it when the data changes
ZIP_TOP = "seqviewer-demo-data"
TAGS = ["demo"]                 # Search "demo" in the Database Browser to find them all

RNA_PROJECT = "2026-05-abc-mouse-rna"
ATAC_PROJECT = "2026-05-abc-mouse-atac"
PERITONEAL_PROJECT = "2026-06-def-mouse-rna"
HUMAN_PROJECT = "2026-07-ghi-human-rna"
TIMES = ["6h", "24h", "3d"]
N_GENES = 4000

# theme: direction, its sub-programs {name: (marker genes, GO/KEGG terms)}, and
# broad terms that take most of the theme's genes. Real GO and KEGG IDs; which
# genes a term lists is made up (terms of one sub-program share most of their
# genes, so they cluster; broad and unrelated terms overlap less).
THEMES = {
    "inflammation": ("UP", {
        "cytokines": ("""Tnf Il1b Il1a Il6 Il12b Il23a Il10 Il18 Il27 Csf3 Csf2 Ptgs2 Ptges
            Edn1 Il1rn Acod1 Nos2 Lcn2""", [
            ("GO:0006954", "inflammatory response", "BP"),
            ("GO:0032496", "response to lipopolysaccharide", "BP"),
            ("GO:0071222", "cellular response to lipopolysaccharide", "BP"),
            ("GO:0002237", "response to molecule of bacterial origin", "BP"),
            ("GO:0032755", "positive regulation of interleukin-6 production", "BP"),
            ("GO:0032760", "positive regulation of tumor necrosis factor production", "BP"),
            ("GO:0032731", "positive regulation of interleukin-1 beta production", "BP"),
            ("GO:0019221", "cytokine-mediated signaling pathway", "BP"),
            ("mmu04060", "Cytokine-cytokine receptor interaction", "KEGG"),
            ("mmu04668", "TNF signaling pathway", "KEGG"),
        ]),
        "tlr_nfkb": ("""Nfkbia Nfkbiz Nfkb1 Nfkb2 Relb Tnfaip3 Socs3 Irak2 Traf1 Tlr2 Cd14
            Myd88 Map3k8 Zc3h12a Ier3 Nlrp3 Cd40 Cd83 Clec4e""", [
            ("GO:0002224", "toll-like receptor signaling pathway", "BP"),
            ("GO:0002755", "MyD88-dependent toll-like receptor signaling pathway", "BP"),
            ("GO:0007249", "canonical NF-kappaB signal transduction", "BP"),
            ("GO:0043123", "positive regulation of canonical NF-kappaB signal transduction", "BP"),
            ("GO:0050727", "regulation of inflammatory response", "BP"),
            ("GO:0071356", "cellular response to tumor necrosis factor", "BP"),
            ("GO:0071347", "cellular response to interleukin-1", "BP"),
            ("mmu04064", "NF-kappa B signaling pathway", "KEGG"),
            ("mmu04620", "Toll-like receptor signaling pathway", "KEGG"),
        ]),
        "chemotaxis": ("Cxcl5 Ccl2 Ccl5 Ccl7 Ccl20 Ccl22 Icam1", [
            ("GO:0006935", "chemotaxis", "BP"),
            ("GO:0030593", "neutrophil chemotaxis", "BP"),
            ("GO:0002548", "monocyte chemotaxis", "BP"),
            ("GO:0050900", "leukocyte migration", "BP"),
            ("GO:0070098", "chemokine-mediated signaling pathway", "BP"),
            ("mmu04062", "Chemokine signaling pathway", "KEGG"),
            ("mmu04657", "IL-17 signaling pathway", "KEGG"),
        ]),
    }, []),
    "interferon": ("UP", {
        "antiviral": ("""Isg15 Ifit2 Rsad2 Oasl1 Oas2 Oas3 Irf7 Irf9 Stat1 Stat2 Usp18 Ifi44
            Ifi44l Ifih1 Rigi Dhx58 Bst2 Zbp1 Herc6 Rtp4 Xaf1 Cmpk2 Isg20 Eif2ak2 Samd9l
            Ddx60 Helz2""", [
            ("GO:0051607", "defense response to virus", "BP"),
            ("GO:0009615", "response to virus", "BP"),
            ("GO:0045071", "negative regulation of viral genome replication", "BP"),
            ("GO:0048525", "negative regulation of viral process", "BP"),
            ("GO:0035456", "response to interferon-beta", "BP"),
            ("GO:0035458", "cellular response to interferon-beta", "BP"),
            ("GO:0060337", "type I interferon-mediated signaling pathway", "BP"),
            ("mmu05164", "Influenza A", "KEGG"),
            ("mmu05160", "Hepatitis C", "KEGG"),
            ("mmu04622", "RIG-I-like receptor signaling pathway", "KEGG"),
        ]),
        "antigen": ("""Cxcl10 Cxcl9 Gbp5 Psmb8 Psmb9 Tap1 Tap2 Trim21 Trim25 Parp14 Parp9
            Dtx3l Sp100 Pml Ly6e Lgals3bp Nmi""", [
            ("GO:0002474", "antigen processing and presentation of peptide antigen via MHC class I", "BP"),
            ("GO:0002479", "antigen processing and presentation of exogenous peptide antigen via MHC class I, TAP-dependent", "BP"),
            ("GO:0034341", "response to type II interferon", "BP"),
            ("GO:0071346", "cellular response to type II interferon", "BP"),
            ("GO:0002250", "adaptive immune response", "BP"),
            ("mmu04612", "Antigen processing and presentation", "KEGG"),
        ]),
    }, []),
    "cell_cycle": ("DOWN", {
        "mitosis": ("""Mki67 Top2a Ccnb1 Ccnb2 Cdk1 Ccna2 Cdc20 Bub1 Bub1b Plk1 Aurka Aurkb
            Kif11 Kif20a Kif2c Cenpf Cenpe Espl1 Ndc80 Nuf2 Smc2 Smc4 Ttk Mad2l1""", [
            ("GO:0051301", "cell division", "BP"),
            ("GO:0000278", "mitotic cell cycle", "BP"),
            ("GO:0007059", "chromosome segregation", "BP"),
            ("GO:0000070", "mitotic sister chromatid segregation", "BP"),
            ("GO:0007052", "mitotic spindle organization", "BP"),
            ("mmu04110", "Cell cycle", "KEGG"),
        ]),
        "replication": ("""Ccne1 Ccne2 Mcm2 Mcm3 Mcm4 Mcm5 Mcm6 Mcm7 Pcna E2f1 Rrm2 Tyms Cdc6
            Cdt1 Rad51 Chek1 Tk1 Hells Lig1""", [
            ("GO:0006260", "DNA replication", "BP"),
            ("GO:0006270", "DNA replication initiation", "BP"),
            ("GO:0006281", "DNA repair", "BP"),
            ("GO:0000724", "double-strand break repair via homologous recombination", "BP"),
            ("GO:0000082", "G1/S transition of mitotic cell cycle", "BP"),
            ("mmu03030", "DNA replication", "KEGG"),
            ("mmu03440", "Homologous recombination", "KEGG"),
        ]),
    }, [("GO:0007049", "cell cycle", "BP"), ("GO:0022402", "cell cycle process", "BP")]),
    "metabolism": ("DOWN", {
        "oxphos": ("""Ndufa1 Ndufa2 Ndufa4 Ndufa5 Ndufa6 Ndufa8 Ndufa9 Ndufb3 Ndufb5 Ndufb6
            Ndufb8 Ndufb9 Ndufs1 Ndufs2 Ndufs3 Ndufs7 Ndufv1 Ndufv2 Uqcrc1 Uqcrc2 Uqcrfs1
            Uqcrb Cyc1 Cox4i1 Cox5a Cox6c Cox7c Atp5f1a Atp5f1b Atp5po""", [
            ("GO:0006119", "oxidative phosphorylation", "BP"),
            ("GO:0006120", "mitochondrial electron transport, NADH to ubiquinone", "BP"),
            ("GO:0032981", "mitochondrial respiratory chain complex I assembly", "BP"),
            ("GO:0009060", "aerobic respiration", "BP"),
            ("GO:0015986", "proton motive force-driven ATP synthesis", "BP"),
            ("mmu00190", "Oxidative phosphorylation", "KEGG"),
            ("mmu04714", "Thermogenesis", "KEGG"),
        ]),
        "tca_fao": ("Sdha Sdhb Sdhc Sdhd Idh3a Mdh2 Ogdh Fh1 Aco2 Cpt1a Acadm Acadl Hadha Hadhb", [
            ("GO:0006099", "tricarboxylic acid cycle", "BP"),
            ("GO:0006635", "fatty acid beta-oxidation", "BP"),
            ("GO:0006631", "fatty acid metabolic process", "BP"),
            ("GO:0006629", "lipid metabolic process", "BP"),
            ("mmu00020", "Citrate cycle (TCA cycle)", "KEGG"),
            ("mmu01212", "Fatty acid metabolism", "KEGG"),
        ]),
    }, [("GO:0045333", "cellular respiration", "BP")]),
    "remodeling": ("UP", {
        "ecm": ("""Col1a1 Col1a2 Col3a1 Col4a1 Col5a1 Col6a1 Fn1 Spp1 Mmp2 Mmp3 Mmp9 Mmp12
            Mmp14 Timp1 Lox Loxl2 Postn Tnc Sparc Vcan Fbn1 Serpinh1""", [
            ("GO:0030198", "extracellular matrix organization", "BP"),
            ("GO:0030199", "collagen fibril organization", "BP"),
            ("GO:0022617", "extracellular matrix disassembly", "BP"),
            ("GO:0007160", "cell-matrix adhesion", "BP"),
            ("mmu04512", "ECM-receptor interaction", "KEGG"),
        ]),
        "migration": ("""Tgfb1 Tgfbi Vegfa Pdgfb Itgb1 Itga5 Itgav Thbs1 Ccn2 Ccn1 Lgals3 Cd44
            Serpine1 Plau Plaur Hbegf Angpt2 Arg1 Mrc1""", [
            ("GO:0001525", "angiogenesis", "BP"),
            ("GO:0016477", "cell migration", "BP"),
            ("GO:0030335", "positive regulation of cell migration", "BP"),
            ("GO:0042060", "wound healing", "BP"),
            ("GO:0007155", "cell adhesion", "BP"),
            ("GO:0007229", "integrin-mediated signaling pathway", "BP"),
            ("mmu04510", "Focal adhesion", "KEGG"),
            ("mmu04151", "PI3K-Akt signaling pathway", "KEGG"),
        ]),
    }, []),
}
# Broad terms that take genes of several themes (same direction)
CROSS_TERMS = [
    ("GO:0006955", "immune response", ["inflammation", "interferon"]),
    ("GO:0045087", "innate immune response", ["inflammation", "interferon"]),
    ("GO:0002376", "immune system process", ["inflammation", "interferon"]),
    ("GO:0050776", "regulation of immune response", ["inflammation", "interferon"]),
    ("GO:0009611", "response to wounding", ["inflammation", "remodeling"]),
]
# Terms of no program: a few significant genes of any kind
OTHER_TERMS = [
    ("GO:0010628", "positive regulation of gene expression", "UP"),
    ("GO:0045944", "positive regulation of transcription by RNA polymerase II", "UP"),
    ("GO:0007165", "signal transduction", "UP"),
    ("GO:0006915", "apoptotic process", "UP"),
    ("GO:0043066", "negative regulation of apoptotic process", "UP"),
    ("GO:0001666", "response to hypoxia", "UP"),
    ("GO:0070374", "positive regulation of ERK1 and ERK2 cascade", "UP"),
    ("GO:0006468", "protein phosphorylation", "DOWN"),
    ("GO:0034599", "cellular response to oxidative stress", "DOWN"),
    ("GO:0008285", "negative regulation of cell population proliferation", "DOWN"),
]


def _markers():
    """{mouse symbol: (theme, sub-program)} in THEMES order."""
    out = {}
    for theme, (_direction, subs, _broad) in THEMES.items():
        for sub, (genes, _terms) in subs.items():
            for g in genes.split():
                out.setdefault(g, (theme, sub))
    return out


TIME_WEIGHT = {  # how strongly each theme responds at each timepoint (time course)
    "6h": {"inflammation": 1.0, "interferon": 0.5, "cell_cycle": 0.2, "metabolism": 0.1, "remodeling": 0.1},
    "24h": {"inflammation": 0.6, "interferon": 1.0, "cell_cycle": 1.0, "metabolism": 0.5, "remodeling": 0.4},
    "3d": {"inflammation": 0.2, "interferon": 0.4, "cell_cycle": 0.5, "metabolism": 1.0, "remodeling": 1.0},
}
# LPS 24h in the two independent studies. Monocyte-derived macrophages do not
# divide, and their remodeling genes go the other way: what meta-analysis shows
# as not reproduced (cell cycle) and as discordant (remodeling).
PERITONEAL_WEIGHT = {"inflammation": 0.8, "interferon": 0.9, "cell_cycle": 0.4,
                     "metabolism": 0.6, "remodeling": 0.2}
HUMAN_WEIGHT = {"inflammation": 1.0, "interferon": 0.8, "cell_cycle": 0.0,
                "metabolism": 0.4, "remodeling": -0.4}


#: TFs whose activity changes in the demo: (change of the deviation z-score, theme of the genes
#: near their motif sites). IRF3 and REL are switched on by phosphorylation: activity only.
DEMO_TF_ACTIVITY = {
    "STAT1": (9.0, "interferon"), "STAT2": (8.4, "interferon"), "IRF9": (7.8, "interferon"),
    "IRF7": (6.1, "interferon"), "IRF3": (5.4, "interferon"), "NFKB1": (7.2, "inflammation"),
    "NFKB2": (6.6, "inflammation"), "REL": (6.0, "inflammation"), "RELB": (5.1, "inflammation"),
    "FOSB": (3.6, None), "FOXA2": (3.9, None), "E2F1": (-5.8, "cell_cycle"),
    "E2F2": (-4.6, "cell_cycle"), "FOXM1": (-4.2, "cell_cycle"), "PPARG": (-3.7, None),
}


def _demo_tfs(symbols, theme_of, da):
    """(chromVAR table, motif sites) of the TFs among the demo genes. Its own random numbers,
    so the other demo tables stay as they are."""
    import numpy as np
    import pandas as pd
    from scipy.stats import norm
    sys.path.insert(0, str(REPO / "src"))
    from utils.tf_symbols import tf_family
    rng = np.random.default_rng(1424)
    tfs = [s.upper() for s in symbols if tf_family(s) and s != "T"]
    delta = np.array([DEMO_TF_ACTIVITY.get(t, (0.0, None))[0] for t in tfs])
    delta = delta + rng.normal(0, 0.7, size=len(tfs))
    p = np.clip(2 * norm.sf(np.abs(delta)), 1e-300, 1)
    base = rng.normal(0, 1.2, size=len(tfs))
    chromvar = pd.DataFrame({"tf_name": tfs, "mean_zscore_compare": np.round(base + delta, 3),
                             "mean_zscore_base": np.round(base, 3),
                             "delta_zscore": np.round(delta, 3), "p_value": p, "padj": _bh(p)})
    theme = dict(zip(symbols, theme_of))
    near = np.array([theme[g] for g in da["nearest_gene"]])
    sites = []
    for tf in tfs:
        chance = np.full(len(da), 0.09)
        wanted = DEMO_TF_ACTIVITY.get(tf, (0, None))[1]
        if wanted:
            chance[near == wanted] = 0.6
        hit = np.flatnonzero(rng.random(len(da)) < chance)
        strong = (near[hit] == wanted) if wanted else np.zeros(len(hit), bool)
        score = rng.normal(11, 1.2, size=len(hit)) + 2.5 * strong
        sites.append(pd.DataFrame({"peak_id": da["peak_id"].to_numpy()[hit], "motif_id": tf, "tf": tf,
                                   "score": np.round(score, 2).astype("float32")}))
    return chromvar, pd.concat(sites, ignore_index=True)


def _bh(p):
    import numpy as np
    order = np.argsort(p)
    ranked = p[order] * len(p) / (np.arange(len(p)) + 1)
    out = np.minimum.accumulate(ranked[::-1])[::-1]
    res = np.empty_like(out)
    res[order] = np.clip(out, 0, 1)
    return res


def _genes():
    """N_GENES mouse genes with 1:1 human orthologs: every marker gene, the rest random."""
    import pandas as pd
    orth = pd.read_csv(ORTHOLOGS)
    mouse = (orth[orth["species"] == "mouse"]
             .dropna(subset=["source_symbol", "source_ensembl", "human_symbol", "human_ensembl"])
             .drop_duplicates("source_symbol", keep=False)
             .drop_duplicates("human_symbol", keep=False))
    mouse = mouse[~mouse["source_symbol"].str.startswith(("Gm", "Olfr", "Vmn", "Rik"))]
    program = _markers()
    markers = mouse[mouse["source_symbol"].isin(program)]
    rest = mouse[~mouse["source_symbol"].isin(program)].sample(
        n=N_GENES - len(markers), random_state=7)
    genes = (pd.concat([markers, rest]).sample(frac=1, random_state=11)
             .reset_index(drop=True))
    genes["theme"] = genes["source_symbol"].map(lambda g: program.get(g, ("none",))[0])
    genes["sub"] = genes["source_symbol"].map(lambda g: program.get(g, ("", ""))[1])
    return genes


def _de_table(rng, gene_id, symbol, theme, effect, weight, extra_weight):
    """One DESeq2-like table. ``weight``: theme → its weight in this comparison;
    ``extra_weight``: signed weight of each gene outside the five programs."""
    import numpy as np
    import pandas as pd
    from scipy.stats import norm
    n = len(symbol)
    w = np.array([0.0 if t == "none" else weight[t] * (1 if THEMES[t][0] == "UP" else -1)
                  for t in theme])
    w = np.where(theme == "none", extra_weight, w)
    base_mean = np.round(rng.lognormal(5.5, 1.6, size=n), 2)
    lfcse = np.clip(0.9 / np.sqrt(np.log1p(base_mean)), 0.08, 0.9)
    log2fc = effect * w + rng.normal(0, 0.35, size=n)
    stat = log2fc / lfcse
    p = np.clip(2 * norm.sf(np.abs(stat)), 1e-300, 1)
    return pd.DataFrame({"gene_id": gene_id, "symbol": symbol, "base_mean": base_mean,
                         "log2fc": np.round(log2fc, 4), "lfcse": np.round(lfcse, 4),
                         "stat": np.round(stat, 4), "pvalue": p, "adj_pvalue": _bh(p)})


def _n_sig(df):
    return int(((df["adj_pvalue"] < 0.05) & (df["log2fc"].abs() > 1)).sum())


def _write_manifest(folder: Path, entries) -> None:
    (folder / "seqviewer_manifest.json").write_text(
        json.dumps({"datasets": entries}, indent=2), encoding="utf-8")


def build_demo(root: Path) -> dict:
    """Write the four project folders under ``root``; return their paths and the DE tables."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(20260514)
    genes = _genes()
    n = len(genes)
    symbols = genes["source_symbol"].tolist()
    ensembl = genes["source_ensembl"].tolist()
    theme_of = genes["theme"].to_numpy()
    is_marker = theme_of != "none"
    effect = np.where(is_marker, rng.gamma(2.2, 0.9, size=n), rng.gamma(1.6, 0.8, size=n))

    def responders(share, low, high):
        """Signed weights for a random ``share`` of the genes outside the five programs."""
        pick = (~is_marker) & (rng.random(n) < share)
        return np.where(pick, rng.choice([-1.0, 1.0], size=n) * rng.uniform(low, high, size=n), 0)

    shared = responders(0.08, 0.5, 1.0)          # the rest of the LPS response: every study

    def own():
        return responders(0.04, 0.25, 0.55)      # weaker genes of one study only

    def entry(project, alias, file, dtype, organism="Mus musculus",
              tissue="Bone marrow-derived", **extra):
        return {"alias": alias, "original_filename": file, "dataset_type": dtype,
                "organism": organism, "cell_type": "Macrophage", "tissue": tissue,
                "project_name": project, "tags": TAGS, **extra}

    # ── 1. mouse BMDM time course ────────────────────────────────────────────
    extra = shared + own()
    de = {}
    for t in TIMES:
        de[t] = _de_table(rng, ensembl, symbols, theme_of, effect, TIME_WEIGHT[t],
                          extra * TIME_WEIGHT[t]["interferon"])
    rna = root / RNA_PROJECT
    (rna / "datasets").mkdir(parents=True)
    entries = []
    same = dict(experiment_id=f"{RNA_PROJECT}/LPS", contrast_control="Ctrl")
    for t in TIMES:
        file = f"LPS_{t}_vs_Ctrl_DE.parquet"
        de[t].to_parquet(rna / "datasets" / file, index=False)
        entries.append(entry(RNA_PROJECT, f"LPS {t} vs Ctrl DE", file, "differential_expression",
                             experiment_condition=f"LPS {t} vs Ctrl", timepoint=t,
                             contrast_case=f"LPS_{t}", row_count=n, gene_count=n,
                             significant_genes=_n_sig(de[t]), **same))

    # GO/KEGG results, as a pipeline would deliver them (the significant terms of
    # the UP and the DOWN genes). Terms of one sub-program share a core of its
    # significant genes; broad terms take most genes of their themes; the other
    # terms a few significant genes of any kind.
    universe = 18000
    sub_of = genes["sub"].to_numpy()
    for t in TIMES:
        df = de[t]
        sig = df[(df["adj_pvalue"] < 0.05) & (df["log2fc"].abs() > 1)]
        up = (sig["log2fc"] > 0).to_numpy()
        n_dir = {"UP": int(up.sum()), "DOWN": int((~up).sum())}
        rows = []

        def pick(pool, frac):
            if not pool:
                return []
            k = min(len(pool), max(1, int(round(len(pool) * frac))))
            return list(rng.choice(pool, size=k, replace=False))

        def pool_of(direction, theme=None, sub=None):
            mask = up if direction == "UP" else ~up
            if theme:
                mask = mask & (theme_of[sig.index] == theme)
            if sub:
                mask = mask & (sub_of[sig.index] == sub)
            return sig[mask]["symbol"].tolist()

        def add(term_id, desc, onto, direction, members, log10p):
            if len(members) < 3 or log10p < 1.4:
                return
            bg = int(rng.integers(max(60, 3 * len(members)), 900))
            rows.append({"term_id": term_id, "description": desc, "ontology": onto,
                         "gene_set": f"KEGG_{direction}" if onto == "KEGG" else f"{direction}_{onto}",
                         "direction": direction, "gene_count": len(members),
                         "gene_ratio": f"{len(members)}/{n_dir[direction]}",
                         "bg_ratio": f"{bg}/{universe}", "pvalue": 10 ** -log10p,
                         "gene_symbols": "/".join(members)})

        for theme, (direction, subs, broad) in THEMES.items():
            strength = TIME_WEIGHT[t][theme]
            whole = pool_of(direction, theme)
            for sub, (_genes_text, terms) in subs.items():
                pool = pool_of(direction, theme, sub)
                if len(pool) < 4:
                    continue
                core = pick(pool, 0.55)
                rest = [g for g in pool if g not in core]
                siblings = [g for g in whole if g not in pool]
                for k, (term_id, desc, onto) in enumerate(terms):
                    members = core + pick(rest, rng.uniform(0, 0.8))
                    if rng.random() < 0.4:
                        members += pick(siblings, 0.1)
                    add(term_id, desc, onto, direction, members,
                        strength * rng.uniform(6, 18) - k * 0.3)
            for k, (term_id, desc, onto) in enumerate(broad):
                add(term_id, desc, onto, direction, pick(whole, 0.85),
                    strength * rng.uniform(8, 18) - k * 0.3)
        for term_id, desc, themes in CROSS_TERMS:
            members = [g for th in themes for g in pick(pool_of("UP", th), 0.5)]
            add(term_id, desc, "BP", "UP", members,
                max(TIME_WEIGHT[t][th] for th in themes) * rng.uniform(6, 16))
        for term_id, desc, direction in OTHER_TERMS:
            pool = pool_of(direction)
            add(term_id, desc, "BP", direction, pick(pool, rng.uniform(0.04, 0.12)),
                rng.uniform(1.5, 4.5))
        go = pd.DataFrame(rows).sort_values("pvalue").reset_index(drop=True)
        go["fdr"] = _bh(go["pvalue"].to_numpy())
        go["qvalue"] = go["fdr"] * 0.9
        file = f"LPS_{t}_vs_Ctrl_GO.parquet"
        go.to_parquet(rna / "datasets" / file, index=False)
        entries.append(entry(RNA_PROJECT, f"LPS {t} vs Ctrl GO+KEGG", file, "go_analysis",
                             experiment_condition=f"LPS {t} vs Ctrl", timepoint=t,
                             contrast_case=f"LPS_{t}", row_count=len(go), **same))

    # time-course modules (Multi-Group): one module per theme, shaped like its
    # response over Ctrl / 6h / 24h / 3d; module 0 = unassigned genes
    samples = [f"{c}_{r}" for c in ["Ctrl"] + [f"LPS_{t}" for t in TIMES] for r in (1, 2, 3)]
    rows = []
    for module, (theme, (direction, _g, _t)) in enumerate(THEMES.items(), start=1):
        sign = 1 if direction == "UP" else -1
        shape = [0.0] + [3 * sign * TIME_WEIGHT[t][theme] for t in TIMES]
        for gi in np.flatnonzero(theme_of == theme):
            rows.append((gi, module, shape))
    for gi in rng.choice(np.flatnonzero(~is_marker), size=15, replace=False):
        rows.append((gi, 0, [0, 0.3, -0.2, 0.1]))
    table = []
    for gi, module, shape in rows:
        base = rng.uniform(4, 10)
        values = []
        for level in shape:
            values += list(base + level * rng.uniform(0.7, 1.2) + rng.normal(0, 0.25, 3))
        table.append([ensembl[gi], symbols[gi], *np.round(values, 3),
                      float(10 ** -rng.uniform(3, 20)) if module else 0.2, module])
    mg = pd.DataFrame(table, columns=["gene_id", "gene_symbol", *samples, "padj", "cluster_id"])
    mg.to_parquet(rna / "datasets" / "LPS_time_course_modules.parquet", index=False)
    entries.append(entry(RNA_PROJECT, "LPS time course modules",
                         "LPS_time_course_modules.parquet", "multi_group",
                         experiment_condition="Ctrl / 6h / 24h / 3d",
                         experiment_id=f"{RNA_PROJECT}/LPS", row_count=len(mg)))
    _write_manifest(rna, entries)

    # ── 2. ATAC of the same cells at 24h, following the RNA response ─────────
    atac = root / ATAC_PROJECT
    (atac / "datasets").mkdir(parents=True)
    responding = np.flatnonzero(is_marker)
    gene_idx = np.concatenate([np.repeat(responding, 2), rng.integers(0, n, size=8600)])
    m = len(gene_idx)
    categories = ["Promoter (<=1kb)", "Promoter (1-2kb)", "5' UTR", "Exon", "Intron",
                  "3' UTR", "Downstream (<=300bp)", "Distal Intergenic"]
    share = [0.24, 0.06, 0.02, 0.05, 0.31, 0.02, 0.01, 0.29]
    annotation = rng.choice(categories, size=m, p=share)
    promoter = np.char.startswith(annotation.astype(str), "Promoter")
    dist = np.where(promoter, rng.integers(-2000, 2000, size=m), rng.integers(-80000, 80000, size=m))
    rna_lfc = de["24h"]["log2fc"].to_numpy()[gene_idx]
    linked = rng.random(m) < np.where(promoter, 0.7, 0.3)
    lfc = np.where(linked, 0.8 * rna_lfc, 0) + rng.normal(0, 0.45, size=m)
    se = rng.uniform(0.12, 0.4, size=m)
    from scipy.stats import norm
    p = np.clip(2 * norm.sf(np.abs(lfc / se)), 1e-300, 1)
    chrom = rng.choice([f"chr{i}" for i in range(1, 20)] + ["chrX"], size=m)
    start = rng.integers(3_000_000, 150_000_000, size=m)
    order = rng.permutation(m)
    da = pd.DataFrame({"peak_id": [f"Peak_{i + 1:05d}" for i in range(m)],
                       "chromosome": chrom[order], "peak_start": start[order],
                       "peak_end": (start + rng.integers(200, 1500, size=m))[order],
                       "base_mean": np.round(rng.lognormal(4.5, 1.0, size=m), 2),
                       "log2fc": np.round(lfc[order], 4), "lfcse": np.round(se[order], 4),
                       "pvalue": p[order], "adj_pvalue": _bh(p)[order],
                       "nearest_gene": [symbols[i] for i in gene_idx[order]],
                       "annotation": annotation[order], "distance_to_tss": dist[order]})
    da.to_parquet(atac / "datasets" / "LPS_24h_vs_Ctrl_DA.parquet", index=False)
    chromvar, motif_sites = _demo_tfs(symbols, theme_of, da)
    chromvar.to_parquet(atac / "datasets" / "LPS_24h_vs_Ctrl_chromVAR_DiffTF.parquet", index=False)
    _write_manifest(atac, [entry(
        ATAC_PROJECT, "LPS 24h vs Ctrl DA", "LPS_24h_vs_Ctrl_DA.parquet",
        "differential_accessibility", experiment_condition="LPS 24h vs Ctrl", timepoint="24h",
        experiment_id=f"{ATAC_PROJECT}/LPS", contrast_case="LPS_24h",
        contrast_control="Ctrl", row_count=m), entry(
        ATAC_PROJECT, "LPS 24h vs Ctrl chromVAR", "LPS_24h_vs_Ctrl_chromVAR_DiffTF.parquet",
        "chromvar_diff_tf", experiment_condition="LPS 24h vs Ctrl", timepoint="24h",
        experiment_id=f"{ATAC_PROJECT}/LPS", contrast_case="LPS_24h", contrast_control="Ctrl",
        row_count=len(chromvar))])

    # ── 3./4. two independent LPS 24h studies (DE only) ─────────────────────
    def study(project, alias, file, weight, gene_id, symbol, organism, tissue, control):
        detected = is_marker | (rng.random(n) > 0.09)          # ~9% not detected
        jitter = rng.lognormal(0, 0.35, size=n)                  # each study's own sizes
        df = _de_table(rng, gene_id, symbol, theme_of, effect * jitter, weight,
                       shared * weight["interferon"] + own())
        df = df[detected].reset_index(drop=True)
        folder = root / project
        (folder / "datasets").mkdir(parents=True)
        df.to_parquet(folder / "datasets" / file, index=False)
        _write_manifest(folder, [entry(
            project, alias, file, "differential_expression", organism=organism, tissue=tissue,
            experiment_condition=f"LPS 24h vs {control}", timepoint="24h",
            experiment_id=f"{project}/LPS", contrast_case="LPS_24h", contrast_control=control,
            row_count=len(df), gene_count=len(df), significant_genes=_n_sig(df))])
        return folder, df

    peritoneal, de_peritoneal = study(
        PERITONEAL_PROJECT, "Peritoneal LPS 24h vs PBS DE", "Peritoneal_LPS_24h_vs_PBS_DE.parquet",
        PERITONEAL_WEIGHT, ensembl, symbols, "Mus musculus", "Peritoneal cavity", "PBS")
    human, de_human = study(
        HUMAN_PROJECT, "Human MDM LPS 24h vs Unstim DE", "MDM_LPS_24h_vs_Unstim_DE.parquet",
        HUMAN_WEIGHT, genes["human_ensembl"].tolist(), genes["human_symbol"].tolist(),
        "Homo sapiens", "Monocyte-derived", "Unstim")

    return {"rna": rna, "atac": atac, "peritoneal": peritoneal, "human": human,
            "motif_sites": motif_sites, "de": de, "de_peritoneal": de_peritoneal, "de_human": de_human}


PROJECT_KEYS = [(RNA_PROJECT, "rna"), (ATAC_PROJECT, "atac"),
                (PERITONEAL_PROJECT, "peritoneal"), (HUMAN_PROJECT, "human")]


def build_collection(projects: dict, out: Path, release: str = RELEASE) -> Path:
    """A collection copy (collection.json + projects/<id>/) of the demo projects."""
    if out.exists():
        shutil.rmtree(out)
    index = {"collection": COLLECTION, "release": release,
             "generated": f"{release}T09:00:00", "projects": [], "retired": []}
    for pid, key in PROJECT_KEYS:
        dst = out / "projects" / pid
        shutil.copytree(projects[key], dst)
        manifest = json.loads((dst / "seqviewer_manifest.json").read_text(encoding="utf-8"))
        datasets = []
        for item in manifest["datasets"]:
            item.setdefault("dataset_id", _uuid(pid, item["original_filename"]))
            item["file_path"] = item["original_filename"]
            data = (dst / "datasets" / item["file_path"]).read_bytes()
            datasets.append({"dataset_id": item["dataset_id"], "file_path": item["file_path"],
                             "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        (dst / "seqviewer_manifest.json").write_text(json.dumps(manifest, indent=2),
                                                     encoding="utf-8")
        index["projects"].append({"id": pid, "folder": f"projects/{pid}", "datasets": datasets})
    (out / "collection.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    (out / "README.txt").write_text(README_TXT, encoding="utf-8")
    return out


README_TXT = f"""{COLLECTION} (release {RELEASE}) for CMG-SeqViewer

Synthetic data: made-up numbers on real gene names, free to use for learning.

To import it all: Database Browser (Ctrl+B) -> Sync Collection... ->
Choose Zip Files... -> pick this zip (no need to unzip) -> Apply.
To remove it later: type "demo" in the Database Browser's Search box, select
the rows and click Delete Selected.

The use cases in Help section 1a (F1) walk through it.
"""


def _uuid(project: str, file: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"demo-collection/{project}/{file}"))


def write_zip(collection: Path, out: Path) -> Path:
    """Zip the collection folder under ``ZIP_TOP/``; same bytes for the same files."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(p for p in collection.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(f"{ZIP_TOP}/{path.relative_to(collection).as_posix()}",
                                   date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--zip", type=Path, default=DEMO_ZIP, help=f"default: {DEMO_ZIP.relative_to(REPO)}")
    parser.add_argument("--folder", type=Path, help="write the collection folder here instead of a zip")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="seqviewer-demo-") as tmp:
        projects = build_demo(Path(tmp) / "projects")
        if args.folder:
            build_collection(projects, args.folder)
            print(f"{args.folder}")
            return 0
        write_zip(build_collection(projects, Path(tmp) / "collection"), args.zip)
        if args.zip == DEMO_ZIP:
            projects["motif_sites"].to_parquet(MOTIF_SITES, index=False, compression="zstd")
            print(f"{MOTIF_SITES}  {MOTIF_SITES.stat().st_size / 1e6:.2f} MB")
    size = args.zip.stat().st_size / 1e6
    print(f"{args.zip}  {size:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
