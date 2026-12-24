"""
The demo data of the help's use cases (docs/user/help/01a-use-cases.md).

scripts/make_demo_data.py writes a dataset collection; the help tells users to
add it with Sync Collection. These tests check that a fresh build and the zip
committed in the help assets both pass check_manifest and sync in as new
datasets with the names the use cases refer to.
"""

import importlib.util
from pathlib import Path

import pytest

from services.collection_sync import NEW, CollectionCopy, apply, preview
from utils.database_manager import DatabaseManager

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


make_demo_data = _load("make_demo_data")
check_manifest = _load("check_manifest")

# the dataset names Help section 1a uses
CASE_DATASETS = {
    "LPS 6h vs Ctrl DE", "LPS 24h vs Ctrl DE", "LPS 3d vs Ctrl DE",
    "LPS 6h vs Ctrl GO+KEGG", "LPS 24h vs Ctrl GO+KEGG", "LPS 3d vs Ctrl GO+KEGG",
    "LPS time course modules", "LPS 24h vs Ctrl DA", "LPS 24h vs Ctrl chromVAR",
    "Peritoneal LPS 24h vs PBS DE", "Human MDM LPS 24h vs Unstim DE",
}


def _sync(db, path):
    with CollectionCopy([Path(path)]) as copy:
        plan = preview(db, copy)
        return plan, apply(db, copy, plan)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("demo")
    projects = make_demo_data.build_demo(root / "projects")
    return make_demo_data.build_collection(projects, root / "collection")


def test_every_project_passes_check_manifest(built):
    folders = sorted(p for p in (built / "projects").iterdir() if p.is_dir())
    assert len(folders) == 4
    for folder in folders:
        problems, count = check_manifest.check(folder)
        assert problems == [] and count > 0, folder.name


@pytest.mark.parametrize("source", ["fresh build", "committed zip"])
def test_syncs_in_as_new_datasets_with_the_names_the_help_uses(source, built, tmp_path):
    path = built if source == "fresh build" else make_demo_data.DEMO_ZIP
    assert Path(path).exists(), path
    db = DatabaseManager(database_dir=tmp_path / "db")
    plan, result = _sync(db, path)
    assert plan.counts()[NEW] == len(CASE_DATASETS) == len(plan.items)
    assert not result["failed"]
    metas = db.metadata_list
    assert {m.alias for m in metas} == CASE_DATASETS
    assert all("demo" in (m.tags or []) for m in metas)
    organisms = {m.alias: m.organism for m in metas}
    assert organisms["Human MDM LPS 24h vs Unstim DE"] == "Homo sapiens"
    assert organisms["LPS 24h vs Ctrl DE"] == "Mus musculus"
