"""ATAC-seq results open from CSV/TSV, with the columns common tools write."""
import io
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from models.data_models import DatasetType  # noqa: E402
from utils.atac_seq_loader import ATACSeqLoader  # noqa: E402
from utils.data_loader import DataLoader  # noqa: E402
from utils.dataset_detection import load_any_dataset  # noqa: E402

TOOLS = {
    "diffbind": ("seqnames,start,end,width,strand,Conc,Conc_B,Conc_A,Fold,p-value,FDR\n"
                 "1,100,300,201,*,5,6,4,2.5,0.001,0.01\n2,500,900,401,*,5,4,6,-2,0.002,0.02\n",
                 ["1:100-300", "2:500-900"]),
    "diffbind_rownames": ('"",seqnames,start,end,Conc,Fold,p.value,FDR\n'
                          "17,chr1,100,300,5,2.5,0.001,0.01\n4,chrX,500,900,5,-2,0.002,0.02\n",
                          ["chr1:100-300", "chrX:500-900"]),
    "deseq2_rownames": ('"",baseMean,log2FoldChange,lfcSE,stat,pvalue,padj\n'
                        "peak_1,50,2.5,.2,9,0.001,0.01\npeak_2,40,-2,.2,-9,0.002,0.02\n",
                        ["peak_1", "peak_2"]),
    "limma": ("peak_id,logFC,AveExpr,t,P.Value,adj.P.Val,B\n"
              "a,2.5,5,9,0.001,0.01,3\nb,-2,5,-9,0.002,0.02,3\n", ["a", "b"]),
}


@pytest.mark.parametrize("suffix,sep", [(".csv", ","), (".tsv", "\t"), (".txt", "\t")])
@pytest.mark.parametrize("tool", TOOLS)
def test_tool_output_opens_without_manual_mapping(tmp_path, tool, suffix, sep):
    text, ids = TOOLS[tool]
    path = tmp_path / f"r{suffix}"
    path.write_text(text.replace(",", sep))
    ds = load_any_dataset(path, DataLoader(), dataset_type_hint=DatasetType.ATAC_SEQ)
    df = ds.dataframe
    assert ds.dataset_type == DatasetType.ATAC_SEQ and ds.is_valid
    assert df.peak_id.tolist() == ids and df.log2fc.tolist() == [2.5, -2]
    assert df.pvalue.tolist() == [0.001, 0.002] and df.adj_pvalue.tolist() == [0.01, 0.02]
    if "chromosome" in df:
        assert all(isinstance(c, str) for c in df.chromosome)


@pytest.mark.parametrize("suffix,sep", [(".csv", ","), (".tsv", "\t")])
def test_a_file_with_peak_id_is_detected_and_equals_its_parquet(tmp_path, suffix, sep):
    df = pd.DataFrame({"peak_id": ["Interval_1", "Interval_2"], "chromosome": ["1", "X"],
                       "peak_start": [1, 5], "peak_end": [4, 9], "nearest_gene": ["A", "B"],
                       "annotation": ["Promoter (<=1kb)", "Intergenic"], "distance_to_tss": [0, -9],
                       "base_mean": [5.0, 6.0], "log2fc": [1.0, -1.0], "lfcse": [.1, .1],
                       "pvalue": [.01, .02], "adj_pvalue": [.02, .03]})
    df.to_csv(tmp_path / f"a{suffix}", sep=sep, index=False)
    df.to_parquet(tmp_path / "a.parquet")
    text, parquet = (load_any_dataset(tmp_path / f"a{s}", DataLoader()) for s in (suffix, ".parquet"))
    assert text.dataset_type == parquet.dataset_type == DatasetType.ATAC_SEQ
    pd.testing.assert_frame_equal(text.dataframe, parquet.dataframe, check_dtype=False)
    assert text.metadata["annotation_categories"] == parquet.metadata["annotation_categories"]


def test_row_numbers_are_not_taken_for_peak_ids(tmp_path):
    path = tmp_path / "r.csv"
    path.write_text('"",log2FoldChange,padj\n1,2,0.01\n2,-2,0.02\n')
    with pytest.raises(ValueError, match="peak_id"):
        ATACSeqLoader().load(path)


def test_an_existing_peak_id_is_kept_when_there_are_coordinates():
    df = pd.read_csv(io.StringIO("peak_id,chr,start,end,log2fc,padj\nP1,1,1,2,1,0.1\n"))
    ds = ATACSeqLoader()._map_and_build(df, "x", Path("x.csv"))
    assert ds.dataframe.peak_id.tolist() == ["P1"]


def test_unknown_format_names_the_supported_ones(tmp_path):
    with pytest.raises(ValueError, match=r"\.csv"):
        ATACSeqLoader().load(tmp_path / "x.bed")


def test_open_dialogs_and_drop_accept_every_readable_format():
    pytest.importorskip("PyQt6")
    from gui.main_window import DATA_FILE_FILTER, DATA_FILE_SUFFIXES
    first = DATA_FILE_FILTER.split(";;")[0]
    for s in (".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".txt", ".parquet"):
        assert s in DATA_FILE_SUFFIXES and f"*{s}" in first
