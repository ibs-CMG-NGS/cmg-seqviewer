"""
Dataset collection sync — P1 of docs/planning/COLLECTION_SYNC_PLAN.md (Qt-free).

A *collection* is a set of Import Folder project folders plus a
``collection.json`` index (format: docs/developer/pipeline-integration.md
§9.10). Anyone can build one; the CMG lab collection is the first. The app
reads a local copy of it: a folder, or one or more zip files (a Drive download
of a large folder arrives split into several zips). The app never fetches the
collection itself.

:func:`preview` sorts every dataset into a status (``STATUSES``) without
changing anything. :func:`apply` imports new datasets, replaces changed files,
updates metadata and writes a sync record on each entry
(``PreloadedDatasetMetadata.collection``). The record is what the next sync
compares against, so the copy can be deleted after a sync, and an in-app edit
can be told apart from a collection change. Nothing is ever deleted: a dataset
that left the collection is only reported.

Entries imported before the collection carry other IDs. The preview pairs them
with their collection dataset (P2: mapping CSV, the collection's own renames,
or an identical file) and :func:`apply` moves them to the collection ID, keeping
the old ID in ``previous_ids`` so saved project files and meta recipes still
find them. metadata.json is backed up first.
"""

from __future__ import annotations

import copy as _copy
import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from models.data_models import DatasetType, PreloadedDatasetMetadata

INDEX_NAME = "collection.json"
MANIFEST_NAME = "seqviewer_manifest.json"

#: Fields the collection manages (plan §4): a sync sets them to the collection's
#: value. An in-app edit is kept until the collection changes the same field.
MANAGED_FIELDS = (
    "dataset_type", "alias", "organism", "project_name", "experiment_id",
    "contrast_case", "contrast_control", "experiment_condition", "timepoint",
    "cell_type", "tissue", "researcher", "analysis_date", "genome_build",
    "source", "accession", "samples_case", "samples_control",
    "subjects_case", "subjects_control", "samples", "subjects",
)
#: Fields that describe the file: taken from the collection with a new or replaced file.
CONTENT_FIELDS = (
    "original_filename", "row_count", "gene_count", "significant_genes",
    "sig_genes_criteria_version", "cell_type_count", "sample_count", "peak_caller",
    "expression_schema", "distribution_schema",
)
# notes and tags stay local; the collection only adds tags it did not give before.

NEW = "new"
CONTENT = "content_updated"
METADATA = "metadata_updated"
UNCHANGED = "unchanged"
NOT_IN_COPY = "not_in_copy"
NOT_READY = "file_not_ready"
INVALID = "invalid"
DROPPED = "dropped"
#: Preview order.
STATUSES = (NEW, CONTENT, METADATA, UNCHANGED, NOT_IN_COPY, NOT_READY, INVALID, DROPPED)

#: How an existing entry was paired with a collection dataset, in priority order.
MOVE_BASES = ("mapping", "renamed", "sha256")


class CollectionError(Exception):
    """The given files are not a usable collection copy, or apply was refused."""


# ── Reading a copy (folders and zips) ─────────────────────────────────────

def _safe_rel(name: str) -> Optional[str]:
    """A relative POSIX path inside the copy, or None for anything that could
    point outside it (absolute paths, '..', drive letters)."""
    name = str(name).replace("\\", "/").strip()
    if not name or name.startswith("/") or ":" in name:
        return None
    parts = [p for p in PurePosixPath(name).parts if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    return "/".join(parts)


def _sha256_of(fh) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: fh.read(1 << 20), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _file_sha256(path: Path) -> str:
    with open(path, "rb") as fh:
        return _sha256_of(fh)


class _FolderSource:
    def __init__(self, root: Path):
        self.root = root
        self.label = str(root)

    def has(self, rel: str) -> bool:
        return (self.root / rel).is_file()

    def has_dir(self, rel: str) -> bool:
        return (self.root / rel).is_dir()

    def size(self, rel: str) -> int:
        return (self.root / rel).stat().st_size

    def open(self, rel: str):
        return open(self.root / rel, "rb")

    def local_path(self, rel: str, scratch: Callable[[], Path]) -> Path:
        return self.root / rel


class _ZipSource:
    def __init__(self, zf: zipfile.ZipFile, prefix: str, label: str):
        self.zf = zf
        self.label = label
        self.members: Dict[str, zipfile.ZipInfo] = {}
        self.dirs: set = set()
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if prefix:
                if not name.startswith(prefix + "/"):
                    continue
                name = name[len(prefix) + 1:]
            rel = _safe_rel(name)
            if rel is None:
                continue
            self.members[rel] = info
            parts = rel.split("/")
            for i in range(1, len(parts)):
                self.dirs.add("/".join(parts[:i]))

    def has(self, rel: str) -> bool:
        return rel in self.members

    def has_dir(self, rel: str) -> bool:
        return rel in self.dirs

    def size(self, rel: str) -> int:
        return self.members[rel].file_size

    def open(self, rel: str):
        return self.zf.open(self.members[rel])

    def local_path(self, rel: str, scratch: Callable[[], Path]) -> Path:
        # extracted under our own name: a member name never decides where we write
        dest = scratch() / f"{uuid.uuid4().hex[:8]}_{PurePosixPath(rel).name}"
        with self.zf.open(self.members[rel]) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)
        return dest


def _folder_root(path: Path) -> Optional[Path]:
    """The folder itself, or the one folder inside it that holds the collection
    (an extracted download keeps the shared folder's name as a top folder)."""
    def is_root(p: Path) -> bool:
        return (p / INDEX_NAME).is_file() or (p / "projects").is_dir()

    if is_root(path):
        return path
    for child in sorted(path.iterdir()):
        if child.is_dir() and is_root(child):
            return child
    return None


def _zip_prefix(names: Iterable[str]) -> Optional[str]:
    """Top folder inside a zip: where collection.json is, else what comes before
    ``projects/`` (a split download part without the index). None: no collection
    files in this zip."""
    names = [n.replace("\\", "/") for n in names]
    indexes = [n for n in names if PurePosixPath(n).name == INDEX_NAME]
    if indexes:
        best = min(indexes, key=lambda n: len(PurePosixPath(n).parts))
        parent = str(PurePosixPath(best).parent)
        return "" if parent == "." else parent
    for name in names:
        parts = PurePosixPath(name).parts
        if "projects" in parts[:-1]:
            return "/".join(parts[:parts.index("projects")])
    return None


class CollectionCopy:
    """A local copy of a collection: one or more folders and/or zip files read as
    one copy. Use as a context manager (closes zips, removes extracted files)."""

    def __init__(self, paths: Sequence[Path]):
        self._sources: list = []
        self._zips: List[zipfile.ZipFile] = []
        self._scratch: Optional[Path] = None
        self._sha_cache: Dict[str, str] = {}
        try:
            self._open(paths)
        except Exception:
            self.close()
            raise

    def _open(self, paths: Sequence[Path]) -> None:
        if not paths:
            raise CollectionError("no collection copy given")
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                root = _folder_root(path)
                if root is None:
                    raise CollectionError(
                        f"{path}: not a collection copy (no {INDEX_NAME} or projects/ folder)")
                self._sources.append(_FolderSource(root))
            elif path.is_file() and zipfile.is_zipfile(path):
                zf = zipfile.ZipFile(path)
                self._zips.append(zf)
                prefix = _zip_prefix(zf.namelist())
                if prefix is None:
                    raise CollectionError(f"{path}: the zip holds no collection files")
                self._sources.append(_ZipSource(zf, prefix, str(path)))
            else:
                raise CollectionError(f"{path}: not a folder or a zip file")

        indexes = []
        for src in self._sources:
            if src.has(INDEX_NAME):
                try:
                    with src.open(INDEX_NAME) as fh:
                        indexes.append(json.loads(fh.read().decode("utf-8")))
                except (ValueError, UnicodeDecodeError) as e:
                    raise CollectionError(f"{src.label}: {INDEX_NAME} is not valid JSON ({e})")
        if not indexes:
            raise CollectionError(
                f"no {INDEX_NAME} in the given copy. Download the project folders together "
                f"with {INDEX_NAME} (or the whole collection folder), and pick all of the "
                "downloaded zip files together")
        keys = {(str(i.get("collection") or ""), str(i.get("release") or ""),
                 str(i.get("generated") or "")) for i in indexes}
        if len(keys) > 1:
            raise CollectionError("the given files come from different collection releases")
        index = indexes[0]
        if not isinstance(index.get("projects"), list):
            raise CollectionError(f"{INDEX_NAME} has no projects list")
        if not str(index.get("collection") or "").strip():
            raise CollectionError(f"{INDEX_NAME} has no collection name")
        self.index: Dict[str, Any] = index

    # identity
    @property
    def name(self) -> str:
        return str(self.index.get("collection") or "").strip()

    @property
    def release(self) -> str:
        return str(self.index.get("release") or "")

    @property
    def generated(self) -> str:
        return str(self.index.get("generated") or "")

    # files
    def _source(self, rel: str):
        for src in self._sources:
            if src.has(rel):
                return src
        return None

    def has(self, rel: str) -> bool:
        return self._source(rel) is not None

    def has_dir(self, rel: str) -> bool:
        return any(src.has_dir(rel) for src in self._sources)

    def size(self, rel: str) -> int:
        return self._source(rel).size(rel)

    def sha256(self, rel: str) -> str:
        if rel not in self._sha_cache:
            with self._source(rel).open(rel) as fh:
                self._sha_cache[rel] = _sha256_of(fh)
        return self._sha_cache[rel]

    def read_json(self, rel: str) -> Any:
        with self._source(rel).open(rel) as fh:
            return json.loads(fh.read().decode("utf-8"))

    def local_path(self, rel: str) -> Path:
        """A real file for ``rel`` (zip members are extracted to a scratch folder)."""
        return self._source(rel).local_path(rel, self._scratch_dir)

    def _scratch_dir(self) -> Path:
        if self._scratch is None:
            self._scratch = Path(tempfile.mkdtemp(prefix="cmg-collection-"))
        return self._scratch

    def close(self) -> None:
        for zf in self._zips:
            zf.close()
        self._zips = []
        if self._scratch is not None:
            shutil.rmtree(self._scratch, ignore_errors=True)
            self._scratch = None

    def __enter__(self) -> "CollectionCopy":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


# ── Preview ───────────────────────────────────────────────────────────────

@dataclass
class SyncItem:
    dataset_id: str
    alias: str
    project: str
    status: str
    detail: str = ""
    changes: List[Dict[str, Any]] = field(default_factory=list)   # field, database, collection, kind
    kept_local: List[str] = field(default_factory=list)   # in-app edits kept (collection unchanged)
    new_tags: List[str] = field(default_factory=list)
    rows: Dict[str, Optional[int]] = field(default_factory=dict)   # database / collection
    columns_added: List[str] = field(default_factory=list)
    columns_removed: List[str] = field(default_factory=list)
    saved_results: List[str] = field(default_factory=list)   # stored meta results using this input
    duplicate_of: str = ""   # existing entry holding the same file under another ID
    no_record: bool = False  # in the database without a sync record
    move_from: str = ""      # existing entry moved to this collection ID (P2)
    move_basis: str = ""     # one of MOVE_BASES
    selected: bool = False
    _meta: Optional[PreloadedDatasetMetadata] = field(default=None, repr=False)
    _folder: str = field(default="", repr=False)
    _file_rel: str = field(default="", repr=False)
    _sha256: str = field(default="", repr=False)

    @property
    def conflicts(self) -> List[Dict[str, Any]]:
        return [c for c in self.changes if c["kind"] == "conflict"]

    def to_dict(self) -> Dict[str, Any]:
        out = {"dataset_id": self.dataset_id, "alias": self.alias, "project": self.project,
               "status": self.status, "selected": self.selected}
        for key in ("detail", "changes", "kept_local", "new_tags", "rows", "columns_added",
                    "columns_removed", "saved_results", "duplicate_of", "no_record",
                    "move_from", "move_basis"):
            value = getattr(self, key)
            if value:
                out[key] = value
        return out


@dataclass
class SyncPlan:
    collection: str
    release: str
    generated: str
    last_synced_release: str
    older_release: bool
    items: List[SyncItem]
    warnings: List[str] = field(default_factory=list)
    moves: List[Dict[str, str]] = field(default_factory=list)   # every pair found: from, to, basis

    def counts(self) -> Dict[str, int]:
        out = {s: 0 for s in STATUSES}
        for item in self.items:
            out[item.status] += 1
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {"collection": self.collection, "release": self.release,
                "generated": self.generated, "last_synced_release": self.last_synced_release,
                "older_release": self.older_release, "counts": self.counts(),
                "conflicts": sum(len(i.conflicts) for i in self.items),
                "warnings": list(self.warnings), "moves": list(self.moves),
                "items": [i.to_dict() for i in self.items]}


def _record(meta: PreloadedDatasetMetadata, name: str) -> Dict[str, Any]:
    rec = meta.collection if isinstance(meta.collection, dict) else {}
    return rec if rec.get("name") == name else {}


_RELEASE_RE = re.compile(r"^(.*?)\.(\d+)$")


def _release_key(release: str, generated: str) -> Tuple[str, int, str]:
    """Release order: ``YYYY-MM-DD`` then ``.2``, ``.3``… for later releases on the
    same day (no number = 1), compared as (date, number) so ``.10`` comes after
    ``.2``; ``generated`` breaks ties."""
    text = str(release or "")
    m = _RELEASE_RE.match(text)
    base, number = (m.group(1), int(m.group(2))) if m else (text, 1)
    return (base, number, str(generated or ""))


def last_synced(db, name: str) -> Optional[Tuple[Tuple[str, int, str], str]]:
    """(order key, release) of the newest release synced from collection ``name``."""
    found = [(_release_key(r.get("release"), r.get("generated")), str(r.get("release") or ""))
             for r in (_record(m, name) for m in db.metadata_list) if r]
    return max(found) if found else None


def _value(meta: PreloadedDatasetMetadata, name: str):
    if name == "dataset_type":
        if meta.dataset_type == DatasetType.UNKNOWN and meta.raw_dataset_type:
            return meta.raw_dataset_type
        return meta.dataset_type.value
    value = getattr(meta, name)
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return "" if value is None else str(value)


def _set_value(local: PreloadedDatasetMetadata, source: PreloadedDatasetMetadata, name: str) -> None:
    if name == "dataset_type":
        local.dataset_type = source.dataset_type
        local.raw_dataset_type = source.raw_dataset_type
        return
    value = getattr(source, name)
    setattr(local, name, _copy.deepcopy(value))


def _field_changes(local, cmeta, record) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Managed-field differences. With a record: collection-only change → update,
    user-only change → kept, both → conflict. Without one we cannot tell who
    changed a value, so a difference is a conflict (default: collection value),
    except where the database value is empty (filling it overwrites nothing)."""
    previous = record.get("fields") if record else None
    changes, kept = [], []
    for name in MANAGED_FIELDS:
        mine, theirs = _value(local, name), _value(cmeta, name)
        if mine == theirs:
            continue
        if not isinstance(previous, dict) or name not in previous:
            kind = "update" if mine in ("", []) else "conflict"
        elif mine == previous[name]:
            kind = "update"
        elif theirs == previous[name]:
            kept.append(name)
            continue
        else:
            kind = "conflict"
        changes.append({"field": name, "database": mine, "collection": theirs, "kind": kind})
    return changes, kept


def _new_tags(local, cmeta, record) -> List[str]:
    given_before = set(record.get("tags") or []) if record else set()
    return [t for t in cmeta.tags if t not in given_before and t not in local.tags]


def _parquet_shape(path: Optional[Path]) -> Tuple[Optional[int], List[str]]:
    if path is None or not Path(path).exists():
        return None, []
    try:
        import pyarrow.parquet as pq
        pf = pq.ParquetFile(path)
        return int(pf.metadata.num_rows), list(pf.schema_arrow.names)
    except Exception:  # noqa: BLE001 — not a parquet file: no shape to show
        return None, []


def _data_rel(copy: CollectionCopy, folder: str, file_path: str) -> Optional[str]:
    name = PurePosixPath(str(file_path).replace("\\", "/")).name
    for rel in (f"{folder}/datasets/{name}", f"{folder}/{name}"):
        if copy.has(rel):
            return rel
    return None


def _file_problem(copy: CollectionCopy, rel: Optional[str], entry: Dict[str, Any]):
    """(status, detail) when the copy's file cannot be used, else None."""
    if rel is None:
        return NOT_IN_COPY, "file not in this copy"
    size = entry.get("size")
    if isinstance(size, int) and copy.size(rel) != size:
        return NOT_READY, (f"size {copy.size(rel)} bytes, collection.json says {size} "
                           "(download incomplete?)")
    if copy.sha256(rel) != entry["sha256"]:
        return NOT_READY, "checksum differs from collection.json (download incomplete or damaged?)"
    return None


def _project_entries(copy: CollectionCopy) -> List[Dict[str, Any]]:
    """Projects from the index with a safe folder and their dataset entries."""
    out = []
    for raw in copy.index.get("projects") or []:
        if not isinstance(raw, dict):
            continue
        pid = str(raw.get("id") or "")
        folder = _safe_rel(raw.get("folder") or (f"projects/{pid}" if pid else ""))
        datasets = [d for d in (raw.get("datasets") or [])
                    if isinstance(d, dict) and str(d.get("dataset_id") or "").strip()]
        out.append({"id": pid or (PurePosixPath(folder).name if folder else ""),
                    "folder": folder, "datasets": datasets})
    return out


def read_mapping(path) -> List[Tuple[str, str]]:
    """(database ID, collection ID) rows of a mapping CSV with the columns
    ``dataset_id`` and ``collection_dataset_id`` (other columns are ignored;
    rows without a collection ID are skipped)."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if not {"dataset_id", "collection_dataset_id"} <= set(reader.fieldnames or []):
                raise CollectionError(
                    f"{path}: a mapping needs the columns dataset_id and collection_dataset_id")
            rows = [(str(r.get("dataset_id") or "").strip(),
                     str(r.get("collection_dataset_id") or "").strip()) for r in reader]
    except OSError as e:
        raise CollectionError(f"{path}: cannot read the mapping ({e})")
    return [(a, b) for a, b in rows if a and b]


def _pair_entries(db, name: str, entries: Dict[str, Dict[str, Any]],
                  retired: Dict[str, Dict[str, Any]], mapping) -> Tuple[Dict[str, Tuple[Any, str]], List[str]]:
    """Existing entries that are a collection dataset under another ID.

    Claims come from the mapping CSV, then the collection's ``retired`` renames,
    then identical files (sha256). A higher claim wins; within one kind, a
    collection ID claimed by several entries, or an entry matching several
    collection IDs, is not paired. Returns ({collection ID: (entry, basis)}, problems)."""
    by_id = {m.dataset_id: m for m in db.metadata_list}
    claims: Dict[str, List[Tuple[str, Any]]] = {basis: [] for basis in MOVE_BASES}
    problems: List[str] = []
    for local_id, cid in mapping or []:
        local = db.get_metadata(local_id)
        if local is None:
            problems.append(f"mapping: {local_id} is not in the database")
        elif local.dataset_id == cid:
            continue   # moved already
        elif cid not in entries:
            problems.append(f"mapping: {cid} is not in collection.json")
        elif cid in by_id:
            problems.append(f"mapping: {cid} is already in the database")
        elif _record(local, name):
            problems.append(f"mapping: {local_id} was already synced from the collection")
        else:
            claims["mapping"].append((cid, local))
    for old_id, why in retired.items():
        cid, local = str(why.get("replaced_by") or ""), by_id.get(old_id)
        if local is not None and cid in entries and cid not in by_id:
            claims["renamed"].append((cid, local))
    by_sha: Dict[str, List[str]] = {}
    for cid, entry in entries.items():
        if cid not in by_id:
            by_sha.setdefault(str(entry["sha256"]), []).append(cid)
    sizes = {entry.get("size") for entry in entries.values()}
    for m in db.metadata_list:
        if m.dataset_id in entries or _record(m, name) or not by_sha:
            continue
        path = db._find_dataset_file(m.file_path)
        if path is None or (None not in sizes and path.stat().st_size not in sizes):
            continue   # cannot be the same file: skip hashing it
        fp = db.input_fingerprint(m.dataset_id)
        for cid in by_sha.get(fp["file_sha256"], []) if fp else []:
            claims["sha256"].append((cid, m))

    pairs: Dict[str, Tuple[Any, str]] = {}
    taken: set = set()
    for basis in MOVE_BASES:
        open_claims = [(cid, m) for cid, m in claims[basis]
                       if cid not in pairs and m.dataset_id not in taken]
        per_cid: Dict[str, set] = {}
        per_local: Dict[str, set] = {}
        for cid, m in open_claims:
            per_cid.setdefault(cid, set()).add(m.dataset_id)
            per_local.setdefault(m.dataset_id, set()).add(cid)
        for cid, m in open_claims:
            if len(per_cid[cid]) > 1:
                msg = (f"{basis}: several entries match collection dataset {cid} "
                       f"({', '.join(sorted(per_cid[cid]))}); none moved")
            elif len(per_local[m.dataset_id]) > 1:
                msg = (f"{basis}: entry {m.dataset_id} matches several collection datasets "
                       f"({', '.join(sorted(per_local[m.dataset_id]))}); not moved")
            else:
                pairs[cid] = (m, basis)
                taken.add(m.dataset_id)
                continue
            if msg not in problems:
                problems.append(msg)
    return pairs, problems


def preview(db, copy: CollectionCopy, mapping: Optional[Sequence[Tuple[str, str]]] = None) -> SyncPlan:
    """Sort every dataset of the copy (and every entry that left the collection)
    into a status. Changes nothing. ``mapping``: (database ID, collection ID)
    pairs from :func:`read_mapping` for entries imported before the collection."""
    from utils.database_manager import _folder_fallback, _normalize_manifest_item

    name = copy.name
    by_id = {m.dataset_id: m for m in db.metadata_list}
    last = last_synced(db, name)
    older = last is not None and _release_key(copy.release, copy.generated) < last[0]
    warnings: List[str] = []
    if older:
        warnings.append(
            f"this copy is release {copy.release or '?'}, older than release {last[1] or '?'} "
            "already synced. Applying it would undo newer changes, so nothing is applied "
            "by default")

    # datasets the collection took out, with the reason (cumulative over releases)
    retired = {str(r.get("dataset_id") or ""): r for r in copy.index.get("retired") or []
               if isinstance(r, dict) and r.get("dataset_id")}
    replaces = {str(r.get("replaced_by")): r for r in retired.values() if r.get("replaced_by")}

    projects = _project_entries(copy)
    entries = {str(e["dataset_id"]): e for p in projects for e in p["datasets"]
               if str(e.get("sha256") or "")}
    pairs, problems = _pair_entries(db, name, entries, retired, mapping)
    warnings.extend(problems)
    moved_from = {m.dataset_id for m, _ in pairs.values()}

    used_by: Dict[str, List[str]] = {}
    for m in db.metadata_list:
        if m.dataset_type == DatasetType.META_ANALYSIS:
            for inp in (m.analysis_recipe or {}).get("inputs") or []:
                used_by.setdefault(str(inp.get("dataset_id") or ""), []).append(m.alias)

    sha_owner: Optional[Dict[str, PreloadedDatasetMetadata]] = None

    def same_file_entry(sha: str) -> Optional[PreloadedDatasetMetadata]:
        # entries imported before the collection carry other IDs (the ID move links them)
        nonlocal sha_owner
        if sha_owner is None:
            sha_owner = {}
            for m in db.metadata_list:
                if not _record(m, name) and m.dataset_id not in moved_from:
                    fp = db.input_fingerprint(m.dataset_id)
                    if fp:
                        sha_owner.setdefault(fp["file_sha256"], m)
        return sha_owner.get(sha)

    items: List[SyncItem] = []
    indexed: set = set()
    for proj in projects:
        pid, folder = proj["id"], proj["folder"]

        def bad(entry, status, detail):
            items.append(SyncItem(dataset_id=str(entry["dataset_id"]),
                                  alias=str(entry.get("alias") or entry.get("file_path") or ""),
                                  project=pid, status=status, detail=detail))

        for entry in proj["datasets"]:
            indexed.add(str(entry["dataset_id"]))
        if not folder:
            for entry in proj["datasets"]:
                bad(entry, INVALID, "project folder in collection.json is not a safe relative path")
            continue
        if not copy.has_dir(folder):
            for entry in proj["datasets"]:
                bad(entry, NOT_IN_COPY, "project not in this copy")
            continue
        manifest_rel = f"{folder}/{MANIFEST_NAME}"
        manifest = None
        problem = ""
        if not copy.has(manifest_rel):
            problem = f"no {MANIFEST_NAME} in the project folder"
        else:
            try:
                manifest = copy.read_json(manifest_rel)
            except (ValueError, UnicodeDecodeError) as e:
                problem = f"{MANIFEST_NAME} is not valid JSON ({e})"
        by_mid: Dict[str, Dict[str, Any]] = {}
        if manifest is not None:
            for raw_item in manifest.get("datasets") or []:
                if isinstance(raw_item, dict):
                    norm = _normalize_manifest_item(raw_item)
                    by_mid[str(norm.get("dataset_id") or "")] = norm
            index_files = {str(e["dataset_id"]): PurePosixPath(str(e.get("file_path") or "")).name
                           for e in proj["datasets"]}
            manifest_files = {k: PurePosixPath(str(v.get("file_path") or "")).name
                              for k, v in by_mid.items()}
            if index_files != manifest_files:
                diff = sorted(set(index_files.items()) ^ set(manifest_files.items()))
                problem = (f"collection.json and {MANIFEST_NAME} list different datasets "
                           f"or files (first difference: {diff[0][1] or diff[0][0]})")
        if problem:
            for entry in proj["datasets"]:
                bad(entry, INVALID, problem)
            warnings.append(f"project {pid}: skipped, {problem}")
            continue

        fallback = _folder_fallback(PurePosixPath(folder).name)
        for entry in proj["datasets"]:
            did = str(entry["dataset_id"])
            if not str(entry.get("sha256") or ""):
                bad(entry, INVALID, "no sha256 for this dataset in collection.json")
                continue
            try:
                cmeta = PreloadedDatasetMetadata.from_dict(by_mid[did])
            except Exception as e:  # noqa: BLE001 — a bad manifest item skips that item only
                bad(entry, INVALID, f"invalid manifest item ({e})")
                continue
            cmeta.file_path = PurePosixPath(cmeta.file_path.replace("\\", "/")).name
            fallback(cmeta)
            item = SyncItem(dataset_id=did, alias=cmeta.alias, project=pid, status=UNCHANGED,
                            _meta=cmeta, _folder=folder, _sha256=str(entry["sha256"]),
                            _file_rel=_data_rel(copy, folder, cmeta.file_path) or "")
            rel = item._file_rel or None
            local = by_id.get(did)
            if local is None and did in pairs:
                local, item.move_basis = pairs[did]
                item.move_from = local.dataset_id
            if local is None:
                issue = _file_problem(copy, rel, entry)
                if issue:
                    item.status, item.detail = issue
                else:
                    item.status, item.selected = NEW, True
                    twin = same_file_entry(item._sha256)
                    old = replaces.get(did)
                    if old is not None and str(old["dataset_id"]) in by_id:   # not paired: ambiguous
                        item.duplicate_of = str(old["dataset_id"])
                        item.selected = False
                        item.detail = (f"the collection renamed entry "
                                       f"'{by_id[item.duplicate_of].alias}' to this ID. Not "
                                       "selected: importing it would add the dataset twice")
                    elif twin is not None:
                        item.duplicate_of = twin.dataset_id
                        item.selected = False
                        item.detail = (f"same file as existing entry '{twin.alias}' "
                                       "(imported before the collection). Not selected: "
                                       "importing it would add the dataset twice")
                items.append(item)
                continue

            record = _record(local, name)
            item.no_record = not record
            if record:
                local_sha = str(record.get("sha256") or "")
            else:
                fp = db.input_fingerprint(local.dataset_id)
                local_sha = fp["file_sha256"] if fp else ""
            item.changes, item.kept_local = _field_changes(local, cmeta, record)
            item.new_tags = _new_tags(local, cmeta, record)
            if local_sha != item._sha256:
                issue = _file_problem(copy, rel, entry)
                if issue:
                    item.status, item.detail = issue
                    items.append(item)
                    continue
                item.status, item.selected = CONTENT, True
                db_rows, db_cols = _parquet_shape(db._find_dataset_file(local.file_path))
                new_rows, new_cols = _parquet_shape(copy.local_path(rel))
                item.rows = {"database": db_rows, "collection": new_rows}
                item.columns_added = [c for c in new_cols if c not in db_cols]
                item.columns_removed = [c for c in db_cols if c not in new_cols]
                ids = {did, local.dataset_id, *local.previous_ids}
                item.saved_results = sorted({a for i in ids for a in used_by.get(i, [])})
            elif item.changes or item.new_tags:
                item.status, item.selected = METADATA, True
            if item.move_from:
                item.selected = True   # unchanged too: the move itself is the change
            items.append(item)

    for m in db.metadata_list:
        rec = _record(m, name)
        if rec and m.dataset_id not in indexed and m.dataset_id not in moved_from:
            why = retired.get(m.dataset_id) or {}
            reason = ", ".join(str(x) for x in (
                why.get("reason"),
                f"now {why['replaced_by']}" if why.get("replaced_by") else "",
                why.get("note"),
                f"retired in {why['retired_in']}" if why.get("retired_in") else "") if x)
            items.append(SyncItem(
                dataset_id=m.dataset_id, alias=m.alias, project=str(rec.get("project") or ""),
                status=DROPPED,
                detail=(f"not in release {copy.release or '?'} of the collection"
                        + (f" ({reason})" if reason else "") + "; kept in the database")))

    order = {s: i for i, s in enumerate(STATUSES)}
    items.sort(key=lambda i: (order[i.status], i.project, i.alias))
    moves = sorted(({"from": m.dataset_id, "to": cid, "basis": basis, "alias": m.alias}
                    for cid, (m, basis) in pairs.items()), key=lambda r: (r["basis"], r["alias"]))
    return SyncPlan(collection=name, release=copy.release, generated=copy.generated,
                    last_synced_release=last[1] if last else "", older_release=older,
                    items=items, warnings=warnings, moves=moves)


# ── Apply ─────────────────────────────────────────────────────────────────

def _make_record(copy: CollectionCopy, item: SyncItem, now: str) -> Dict[str, Any]:
    cmeta = item._meta
    return {"name": copy.name, "release": copy.release, "generated": copy.generated,
            "project": item.project, "sha256": item._sha256, "synced": now,
            "fields": {f: _value(cmeta, f) for f in MANAGED_FIELDS},
            "tags": list(cmeta.tags)}


def _finder(copy: CollectionCopy, folder: str) -> Callable[[str], Optional[Path]]:
    def find(name: str) -> Optional[Path]:
        rel = _data_rel(copy, folder, name)
        return copy.local_path(rel) if rel else None
    return find


def _apply_fields(local, item: SyncItem, keep: Iterable[str]) -> None:
    keep = set(keep or ())
    for change in item.changes:
        if change["field"] not in keep:
            _set_value(local, item._meta, change["field"])
    for tag in item.new_tags:
        if tag not in local.tags:
            local.tags.append(tag)


def _apply_new(db, copy: CollectionCopy, item: SyncItem, now: str) -> None:
    if db.get_metadata(item.dataset_id) is not None:
        raise CollectionError("already in the database (preview is out of date)")
    meta = _copy.deepcopy(item._meta)
    dest_name = db._install_parquet(copy.local_path(item._file_rel), meta.file_path)
    dest = db.datasets_dir / dest_name
    if _file_sha256(dest) != item._sha256:
        dest.unlink(missing_ok=True)
        raise CollectionError("copied file does not match collection.json")
    meta.file_path = dest_name
    find = _finder(copy, item._folder)
    db._install_companions(meta, find)
    db._install_tf_variability(find)
    if not meta.import_date:
        meta.import_date = now
    meta.collection = _make_record(copy, item, now)
    db.metadata_list.append(meta)
    db._file_source_dirs[dest_name] = str(db.datasets_dir)


def _apply_content(db, copy: CollectionCopy, item: SyncItem, local, keep, now: str) -> None:
    target = db._find_dataset_file(local.file_path) or (db.datasets_dir / local.file_path)
    tmp = target.with_name(target.name + ".sync-tmp")
    shutil.copy2(copy.local_path(item._file_rel), tmp)
    if _file_sha256(tmp) != item._sha256:
        tmp.unlink(missing_ok=True)
        raise CollectionError("copied file does not match collection.json")
    os.replace(tmp, target)
    for name in CONTENT_FIELDS:
        setattr(local, name, _copy.deepcopy(getattr(item._meta, name)))
    db._install_companions(local, _finder(copy, item._folder))
    _apply_fields(local, item, keep)
    local.collection = _make_record(copy, item, now)


def _backup_metadata(db) -> str:
    """Copy metadata.json to <database>/backups/ before IDs change. Returns the path."""
    src = Path(db.metadata_file)
    if not src.exists():
        return ""
    folder = Path(db.database_dir) / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = folder / f"metadata-before-id-move-{stamp}.json"
    n = 2
    while dest.exists():
        dest = folder / f"metadata-before-id-move-{stamp}-{n}.json"
        n += 1
    shutil.copy2(src, dest)
    return str(dest)


def _move_id(by_id: Dict[str, Any], item: SyncItem):
    local = by_id.get(item.move_from)
    if local is None:
        raise CollectionError(f"{item.move_from} is no longer in the database")
    if item.dataset_id in by_id:
        raise CollectionError("the collection ID is already in the database")
    old = local.dataset_id
    if old not in local.previous_ids:
        local.previous_ids.append(old)
    local.dataset_id = item.dataset_id
    del by_id[old]
    by_id[local.dataset_id] = local
    return local


def apply(db, copy: CollectionCopy, plan: SyncPlan, selected: Optional[Iterable[str]] = None,
          keep_local: Optional[Dict[str, Iterable[str]]] = None,
          allow_older: bool = False) -> Dict[str, Any]:
    """Apply a preview. ``selected``: dataset IDs to apply (default: the preview's
    default selection). ``keep_local``: dataset ID → fields whose database value
    wins a conflict. Entries that did not change get their sync record refreshed.
    Selected pairs are moved to the collection ID first (metadata.json is backed
    up before). Saves metadata.json once at the end."""
    if _release_key(plan.release, plan.generated) != _release_key(copy.release, copy.generated):
        raise CollectionError("the preview was made from another copy")
    if plan.older_release and not allow_older:
        raise CollectionError(plan.warnings[0] if plan.warnings else "older release")
    wanted = set(selected) if selected is not None else {i.dataset_id for i in plan.items if i.selected}
    keep_local = keep_local or {}
    now = datetime.now().isoformat(timespec="seconds")
    by_id = {m.dataset_id: m for m in db.metadata_list}
    result: Dict[str, Any] = {"imported": [], "replaced": [], "updated": [], "recorded": 0,
                              "moved": [], "backup": "", "failed": []}
    moving = {i.dataset_id for i in plan.items if i.move_from and i.dataset_id in wanted
              and i.status in (UNCHANGED, CONTENT, METADATA)}
    if moving:
        result["backup"] = _backup_metadata(db)
    changed = False
    for item in plan.items:
        local = by_id.get(item.dataset_id)
        if item.move_from:
            if item.dataset_id not in moving:
                continue
            try:
                local = _move_id(by_id, item)
            except Exception as e:  # noqa: BLE001
                result["failed"].append({"dataset_id": item.dataset_id, "alias": item.alias,
                                         "error": str(e)})
                continue
            result["moved"].append({"from": item.move_from, "to": item.dataset_id,
                                    "basis": item.move_basis})
            changed = True
        if item.status == UNCHANGED:
            if local is not None:
                record = _make_record(copy, item, now)
                old = {k: v for k, v in _record(local, copy.name).items() if k != "synced"}
                if old != {k: v for k, v in record.items() if k != "synced"}:
                    local.collection = record
                    result["recorded"] += 1
                    changed = True
            continue
        if item.status not in (NEW, CONTENT, METADATA) or item.dataset_id not in wanted:
            continue
        try:
            if item.status == NEW:
                _apply_new(db, copy, item, now)
                result["imported"].append(item.dataset_id)
            elif local is None:
                raise CollectionError("no longer in the database (preview is out of date)")
            elif item.status == CONTENT:
                _apply_content(db, copy, item, local, keep_local.get(item.dataset_id), now)
                result["replaced"].append(item.dataset_id)
            else:
                _apply_fields(local, item, keep_local.get(item.dataset_id))
                local.collection = _make_record(copy, item, now)
                result["updated"].append(item.dataset_id)
            changed = True
        except Exception as e:  # noqa: BLE001 — one failed dataset must not stop the rest
            result["failed"].append({"dataset_id": item.dataset_id, "alias": item.alias,
                                     "error": str(e)})
    if changed:
        db._save_metadata()
    return result
