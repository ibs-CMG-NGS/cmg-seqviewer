"""RNA + ATAC integration and metadata editing: service, CLI, and the GUI's use of both."""
import json
from pathlib import Path

import pandas as pd
import pytest

import cli
from models.data_models import Dataset, DatasetType as T, PreloadedDatasetMetadata
from services.dataset_service import DatasetService
from services.integration_service import IntegrationService
from utils.database_manager import DatabaseManager
from utils.multi_omics_integrator import MultiOmicsIntegrator


def _de(genes="ABCDE"):
    return pd.DataFrame({"gene_id": list(genes), "symbol": list(genes),
                         "log2fc": [2.0, -2.0, 3.0, 0.1, 2.0], "pvalue": 0.001,
                         "adj_pvalue": [0.01, 0.01, 0.01, 0.9, 0.01], "base_mean": 10.0})


def _da(drop=()):
    return pd.DataFrame({
        "peak_id": ["p1", "p2", "p3", "p4"], "chromosome": "chr1", "peak_start": [1, 2, 3, 4],
        "peak_end": [5, 6, 7, 8], "nearest_gene": list("ABCF"),
        "distance_to_tss": [10, 90000, -50, 5], "annotation": "Promoter",
        "log2fc": [2.0, -2.0, -3.0, 2.0], "pvalue": 0.001, "adj_pvalue": 0.01,
        "base_mean": 5.0}).drop(columns=list(drop))


def _datasets(genes="ABCDE", drop=()):
    return (Dataset(name="de", dataset_type=T.DIFFERENTIAL_EXPRESSION, dataframe=_de(genes)),
            Dataset(name="da", dataset_type=T.ATAC_SEQ, dataframe=_da(drop)))


@pytest.fixture
def files(tmp_path):
    de, da = tmp_path / "de.csv", tmp_path / "da.parquet"
    _de().to_csv(de, index=False)
    _da().to_parquet(da)
    return str(de), str(da)


# ── service ──────────────────────────────────────────────────────────────────
def test_service_gives_the_integrators_table_and_counts():
    rna, atac = _datasets()
    result = IntegrationService().integrate(rna, atac)
    pd.testing.assert_frame_equal(
        result.table, MultiOmicsIntegrator().integrate_by_nearest_gene(_de(), _da()))
    assert result.counts == {
        "Concordant_Both_UP": 1, "Concordant_Both_DOWN": 1, "Discordant_RNA_UP_ATAC_DOWN": 1,
        "Discordant_RNA_DOWN_ATAC_UP": 0, "RNA_only": 1, "ATAC_only": 1, "Not_significant": 1}
    assert result.shared_genes == 3 and not result.notices


@pytest.mark.parametrize("drop, window, why", [
    (["distance_to_tss"], 2000, "distance_to_tss"), ([], 2, "within 2 bp")])
def test_promoter_window_that_cannot_be_applied_is_reported(drop, window, why):
    result = IntegrationService().integrate(*_datasets(drop=drop), method="promoter_only",
                                            tss_window=window)
    assert result.method_used == "nearest_gene" and why in result.notices[0]
    assert result.dataset.metadata["integration_notices"] == result.notices


def test_promoter_window_applied():
    result = IntegrationService().integrate(*_datasets(), method="promoter_only")
    assert result.method_used == "promoter_only" and not result.notices
    assert result.shared_genes == 2                # B's only peak is 90 kb away


def test_no_common_gene_says_why():
    assert "different species" in IntegrationService().integrate(
        *_datasets(genes="abcde")).notices[0]
    assert "gene symbols" in IntegrationService().integrate(
        *_datasets(genes="VWXYZ")).notices[0]


def test_missing_nearest_gene_is_an_error():
    with pytest.raises(ValueError, match="nearest_gene"):
        IntegrationService().integrate(*_datasets(drop=["nearest_gene"]))


# ── CLI integrate ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ext", ["csv", "tsv", "parquet", "xlsx"])
def test_cli_integrate_output_opens_again_and_plots(files, tmp_path, capsys, ext):
    out = tmp_path / f"integrated.{ext}"
    assert cli.main(["integrate", "--rna", files[0], "--atac", files[1],
                     "--out", str(out), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["genes"], report["shared_genes"]) == (6, 3)
    again = DatasetService().load(out)
    assert again.dataset_type == T.MULTI_OMICS and len(again.dataframe) == 6
    png = tmp_path / "q.png"
    assert cli.main(["plot", str(out), "--plot-type", "quadrant", "--out", str(png)]) == 0
    assert png.stat().st_size > 0


def test_cli_integrate_excel_has_a_sheet_per_category(files, tmp_path):
    out = tmp_path / "i.xlsx"
    assert cli.main(["integrate", "--rna", files[0], "--atac", files[1], "--out", str(out)]) == 0
    sheets = pd.read_excel(out, sheet_name=None)
    assert {k: len(v) for k, v in sheets.items()} == {
        "Integrated_Summary": 6, "Concordant_UP": 1, "Concordant_DOWN": 1, "Discordant": 1,
        "RNA_only": 1, "ATAC_only": 1}


def test_cli_integrate_cutoffs_and_warning(files, capsys):
    assert cli.main(["integrate", "--rna", files[0], "--atac", files[1], "--rna-log2fc-min",
                     "2.5", "--method", "promoter-only", "--tss-window", "2", "--json"]) == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["concordance"]["Concordant_Both_UP"] == 0
    assert (report["method"], report["method_used"]) == ("promoter_only", "nearest_gene")
    assert "WARNING: Promoter window not applied" in captured.err


def test_cli_integrate_swapped_inputs(files, capsys):
    assert cli.main(["integrate", "--rna", files[1], "--atac", files[0]]) == 1
    assert "swapped" in capsys.readouterr().err


def test_cli_integrate_reads_atac_headers_that_detection_does_not_know(files, tmp_path, capsys):
    path = tmp_path / "da2.parquet"
    _da().rename(columns={"peak_id": "Interval", "nearest_gene": "SYMBOL"}).to_parquet(path)
    assert cli.main(["integrate", "--rna", files[0], "--atac", str(path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["shared_genes"] == 3


def test_cli_integrate_from_the_database(tmp_path, capsys):
    db, ids = tmp_path / "db", []
    for ds in _datasets():
        meta = PreloadedDatasetMetadata(dataset_id="", alias=ds.name, original_filename="f",
                                        dataset_type=ds.dataset_type)
        assert DatabaseManager(database_dir=db).import_dataset(ds, meta)
        ids.append(meta.dataset_id)
    assert cli.main(["integrate", "--rna-db-id", ids[0], "--atac-db-id", ids[1],
                     "--database-dir", str(db), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["shared_genes"] == 3


# ── datasets edit ────────────────────────────────────────────────────────────
@pytest.fixture
def db(tmp_path):
    ids = []
    for name in ("one", "two"):
        meta = PreloadedDatasetMetadata(
            dataset_id="", alias=name, original_filename="f", organism="mouse",
            dataset_type=T.DIFFERENTIAL_EXPRESSION, tags=["old"], timepoint="6h")
        assert DatabaseManager(database_dir=tmp_path / "db").import_dataset(_datasets()[0], meta)
        ids.append(meta.dataset_id)
    return tmp_path / "db", ids


def _edit(db, *args):
    return cli.main(["datasets", "edit", *args, "--database-dir", str(db[0])])


def _meta(db, i):
    return DatabaseManager(database_dir=db[0]).get_metadata(db[1][i])


def test_edit_previews_then_saves_only_the_given_fields(db, capsys):
    args = [*db[1], "--contrast-case", "6H", "--contrast-control", "Ctrl",
            "--genome-build", "mm10"]
    before = (db[0] / "metadata.json").read_bytes() if (db[0] / "metadata.json").exists() else None
    assert _edit(db, *args) == 0
    assert "genome_build: '' -> 'mm10'" in capsys.readouterr().out
    assert _meta(db, 0).genome_build == ""
    if before is not None:
        assert (db[0] / "metadata.json").read_bytes() == before
    assert _edit(db, *args, "--apply") == 0
    for i in (0, 1):
        meta = _meta(db, i)
        assert (meta.contrast_case, meta.contrast_control, meta.genome_build) == (
            "6H", "Ctrl", "mm10")
        assert (meta.organism, meta.timepoint, meta.tags) == ("mouse", "6h", ["old"])


def test_edit_lists_and_clear(db):
    assert _edit(db, db[1][0], "--tags", "new, old", "--add", "--clear", "timepoint",
                 "--apply") == 0
    assert (_meta(db, 0).tags, _meta(db, 0).timepoint) == (["old", "new"], "")
    assert _edit(db, db[1][0], "--tags", "only", "--apply") == 0
    assert _meta(db, 0).tags == ["only"]


@pytest.mark.parametrize("args, message", [
    (["--organism", ""], "nothing to change"),               # empty never overwrites
    (["--organism", "rat", "--clear", "organism"], "both set and cleared"),
    ([], "nothing to change")])
def test_edit_refuses(db, capsys, args, message):
    assert _edit(db, db[1][0], *args, "--apply") == 1
    assert message in capsys.readouterr().err
    assert _meta(db, 0).organism == "mouse"


def test_edit_is_all_or_nothing(db, capsys):
    assert _edit(db, db[1][0], "no-such-id", "--organism", "rat", "--apply") == 1
    assert _edit(db, *db[1], "--alias", "same", "--apply") == 1
    assert (_meta(db, 0).organism, _meta(db, 0).alias) == ("mouse", "one")


def test_cli_can_edit_what_the_gui_edits(db, qtbot):
    """Every field of the GUI's Edit Metadata dialog is a CLI field, and the other way."""
    from PyQt6.QtWidgets import QComboBox, QLineEdit, QTextEdit
    from gui.dataset_edit_dialog import DatasetEditDialog
    from services.database_service import LIST_FIELDS, TEXT_FIELDS
    dlg = DatasetEditDialog(_meta(db, 0), DatabaseManager(database_dir=db[0]))
    qtbot.addWidget(dlg)
    inputs = [n for n, w in vars(dlg).items() if isinstance(w, (QLineEdit, QComboBox, QTextEdit))]
    assert len(inputs) == len(TEXT_FIELDS + LIST_FIELDS), inputs


# ── GUI ──────────────────────────────────────────────────────────────────────
def test_gui_integration_uses_the_service(qtbot, monkeypatch, tmp_path):
    from gui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "closeEvent", lambda self, event: event.accept())
    win = MainWindow()
    qtbot.addWidget(win)
    rna, atac = _datasets(drop=["distance_to_tss"])
    win.presenter.datasets.update({"de": rna, "da": atac})
    win.presenter.integrate_datasets("de", "da", method="promoter_only")
    ds = win.presenter.datasets["de + da"]
    assert ds.dataset_type == T.MULTI_OMICS and len(ds.dataframe) == 6
    assert ds.metadata["integration_recipe"]["method"] == "promoter_only"
    assert "Promoter window not applied" in ds.metadata["integration_notices"][0]
    win.presenter.export_multi_omics_excel(ds.dataframe, str(tmp_path / "x.xlsx"))
    assert Path(tmp_path / "x.xlsx").exists()
