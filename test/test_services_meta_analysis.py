"""Roadmap P1: MetaAnalysisService (Qt-free) matches the P0 GUI goldens."""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from meta_fixtures import GO_TERMS, check_golden, de_datasets, go_datasets
from models.data_models import Dataset, DatasetType
from services.meta_analysis_service import MetaAnalysisError, MetaAnalysisService

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def svc():
    return MetaAnalysisService()


def test_gene_meta_matches_golden_union(svc):
    ds = de_datasets()
    r = svc.gene_meta([ds["DE_A"], ds["DE_B"], ds["DE_C"]])
    assert r.title == "Meta-analysis: Genes (3 datasets)" and r.kind == "gene"
    # the FDR uses every gene measured in 2+ datasets; 2 significant ones pass no
    # dataset's cutoff, so they are not rows of this table
    measured = [set(ds[k].dataframe["symbol"]) for k in ("DE_A", "DE_B", "DE_C")]
    in_two = {g for g in set.union(*measured) if sum(g in m for m in measured) >= 2}
    assert [n.title for n in r.notices] == ["Significant Genes Not Listed"]
    assert r.notices[0].text.startswith("2 genes have a meta Stouffer FDR ≤ 0.05")
    assert r.summary["n_tested"] == len(in_two) and r.summary["hidden_significant"] == 2
    check_golden("stats_union_ABC", r.table)


def test_meta_fdr_uses_every_measured_gene_whatever_the_cutoffs(svc):
    """The cutoffs choose rows only: a gene's meta FDR is the same in a short table
    and in the table of every gene, and every dataset's own values are shown."""
    ds = de_datasets()
    inputs = [ds["DE_A"], ds["DE_B"], ds["DE_C"]]
    short = svc.gene_meta(inputs).table.set_index("symbol")
    full = svc.gene_meta(inputs, log2fc_min=0.0, adj_pvalue_max=1.0).table.set_index("symbol")
    measured = set().union(*(set(d.dataframe["symbol"]) for d in inputs))
    assert len(full) == len(measured) > len(short)
    for col in ("meta_fdr_stouffer", "meta_fdr_fisher", "meta_fdr_re", "meta_pvalue_stouffer"):
        pd.testing.assert_series_equal(short[col], full.loc[short.index, col])
    assert not svc.gene_meta(inputs, log2fc_min=0.0, adj_pvalue_max=1.0).notices
    # per-dataset columns: the dataset's own values, filled for every measured gene
    a = ds["DE_A"].dataframe.set_index("symbol")
    in_a = full.index.intersection(a.index)
    np.testing.assert_allclose(full.loc[in_a, "DE_A_log2FC"], a.loc[in_a, "log2fc"])
    np.testing.assert_allclose(full.loc[in_a, "DE_A_lfcSE"], a.loc[in_a, "lfcse"])
    assert full.loc[full.index.difference(a.index), "DE_A_log2FC"].isna().all()
    assert "DE_C_lfcSE" not in full.columns          # DE_C has no SE column


def test_gene_meta_matches_golden_common_only(svc):
    ds = de_datasets()
    r = svc.gene_meta([ds["DE_A"], ds["DE_B"]], log2fc_min=0.5, adj_pvalue_max=0.1,
                      common_only=True)
    check_golden("stats_common_AB", r.table)
    assert r.recipe["common_only"] is True


def test_gene_meta_matches_golden_cross_species(svc):
    ds = de_datasets()
    r = svc.gene_meta([ds["DE_A"], ds["DE_M"]], cross_species=True)
    check_golden("stats_cross_species_AM", r.table)
    assert [n.title for n in r.notices] == ["Cross-species Harmonization", "Few Experiments",
                                            "Significant Genes Not Listed"]
    assert "DE_M: mouse → human" in r.notices[0].text


def test_term_meta_matches_golden(svc):
    ds = go_datasets()
    ids = svc.resolve_term_ids(GO_TERMS[:30] + ["GO:9999999"])
    r = svc.term_meta([ds["GO_1"], ds["GO_2"], ds["GO_3"]], ids, include_truncated=True)
    check_golden("go_terms_123", r.table)
    d = r.to_dataset()
    assert d.dataset_type == DatasetType.GO_ANALYSIS
    assert d.metadata["is_go_comparison"] is True
    assert d.metadata["safe_names"] == ["GO_1", "GO_2", "GO_3"]


def test_term_meta_fdr_uses_every_term_of_the_combined_lists(svc):
    ds = go_datasets()
    lists = [ds["GO_1"], ds["GO_2"], ds["GO_3"]]
    few = svc.term_meta(lists, GO_TERMS[:10], include_truncated=True).table.set_index("term_id")
    every = svc.term_meta(lists, GO_TERMS, include_truncated=True).table.set_index("term_id")
    for col in ("meta_fdr_stouffer", "meta_fdr_fisher"):
        pd.testing.assert_series_equal(few[col], every.loc[few.index, col])


def test_resolve_term_ids():
    assert MetaAnalysisService.resolve_term_ids([" go:0000001 ", ""]) == ["GO:0000001"]
    assert MetaAnalysisService.resolve_term_ids(None, ["TP53", "hsa04110", "GO:0006955"]) == \
        ["HSA04110", "GO:0006955"]
    assert MetaAnalysisService.resolve_term_ids(None, ["TP53"]) is None
    assert MetaAnalysisService.resolve_term_ids([], None) is None


def test_errors_instead_of_dialogs(svc):
    de, go = de_datasets(), go_datasets()
    with pytest.raises(MetaAnalysisError) as e:
        svc.gene_meta([de["DE_A"], de["DE_B"]], log2fc_min=99)
    assert e.value.title == "No Results"
    with pytest.raises(MetaAnalysisError) as e:
        svc.term_meta([go["GO_1"], de["DE_A"]], ["GO:0000001"])
    assert e.value.title == "Invalid Dataset Type" and "DE_A" in e.value.text
    with pytest.raises(MetaAnalysisError) as e:
        svc.term_meta([go["GO_1"], go["GO_2"]], None)
    assert e.value.level == "information"
    with pytest.raises(MetaAnalysisError) as e:
        svc.term_meta([go["GO_1"], go["GO_2"]], ["GO:9999999"])
    assert e.value.title == "No Matching Terms"


def test_missing_ortholog_map_is_an_error(tmp_path):
    from utils.ortholog_mapper import OrthologMapper
    svc = MetaAnalysisService(ortholog_mapper=OrthologMapper(tmp_path / "missing.csv.gz"))
    ds = de_datasets()
    with pytest.raises(MetaAnalysisError) as e:
        svc.gene_meta([ds["DE_A"], ds["DE_M"]], cross_species=True)
    assert e.value.title == "Ortholog Map Missing"


def test_single_dataset_with_hits_does_not_crash(svc):
    """Old GUI code raised TypeError (set.union() with no args) after showing the
    table when only one dataset had hits; the service reports it cleanly."""
    ds = de_datasets()
    flat = Dataset(name="FLAT", dataset_type=DatasetType.DIFFERENTIAL_EXPRESSION,
                   dataframe=ds["DE_B"].dataframe.assign(log2fc=0.0))
    r = svc.gene_meta([ds["DE_A"], flat])
    assert r.summary["datasets_with_hits"] == ["DE_A"]
    assert r.summary["unique_per_dataset"]["DE_A"] == len(r.table)


def test_service_runs_without_pyqt6():
    """The service must import and run with PyQt6 import-blocked (CLI/MCP installs)."""
    code = textwrap.dedent(f"""
        import sys
        class _Block:
            def find_spec(self, name, path=None, target=None):
                if name == "PyQt6" or name.startswith("PyQt6."):
                    raise ImportError("PyQt6 blocked")
                return None
        sys.meta_path.insert(0, _Block())
        sys.path[:0] = [{str(ROOT / 'src')!r}, {str(ROOT / 'test')!r}]
        from meta_fixtures import de_datasets, go_datasets, GO_TERMS
        from services.meta_analysis_service import MetaAnalysisService
        ds, go = de_datasets(), go_datasets()
        svc = MetaAnalysisService()
        g = svc.gene_meta([ds["DE_A"], ds["DE_M"]], cross_species=True)
        t = svc.term_meta([go["GO_1"], go["GO_2"]], GO_TERMS[:10])
        assert "PyQt6" not in sys.modules
        print(len(g.table), len(t.table))
    """)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    n_gene, n_term = map(int, out.stdout.split())
    assert n_gene > 0 and n_term > 0
