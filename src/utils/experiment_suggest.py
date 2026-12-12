"""Experiment grouping suggestions for database datasets (roadmap P3).

The *experiment* is the unit of meta-analysis: comparisons that share samples
(several "X vs Control" DE results, their GO results, the time-series / module
result of the same samples) belong to one experiment. This module proposes an
``experiment_id`` (and contrast / timepoint labels) for each dataset. Nothing is
saved here: the GUI ("Suggest Experiments...") and the CLI
(``datasets annotate --apply``) save only what the user confirms.

Evidence, strongest first:

1. ``experiment_id`` already set → kept.
2. ``project_name`` (user-entered, or inferred from a pipeline run folder /
   dataset name — ``YYYY-MM-initials-...``, ``YYYY-initials-...`` or
   ``GSE<number>-...``) → one experiment per project, split when the project
   mixes assays (RNA / ATAC) or control labels.
3. No project: the import batch (same import day + organism) stands in for the
   project, and a project-like name of one batch member (e.g. a multi-group
   result ``2026-05-abc-rna Multi-Group``) names the batch.

Qt-free; works on ``PreloadedDatasetMetadata``.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from models.data_models import DatasetType, PreloadedDatasetMetadata
from utils.meta_audit import parse_contrast

# Dataset types that belong to an experiment (others — expression atlases,
# composition, motifs … — are reference data, not comparisons).
EXPERIMENT_TYPES = (
    DatasetType.DIFFERENTIAL_EXPRESSION,
    DatasetType.GO_ANALYSIS,
    DatasetType.ATAC_SEQ,
    DatasetType.MULTI_GROUP,
)
CONTRAST_TYPES = (
    DatasetType.DIFFERENTIAL_EXPRESSION,
    DatasetType.GO_ANALYSIS,
    DatasetType.ATAC_SEQ,
)

BASIS_EXISTING = "already set"
BASIS_PROJECT = "project"
BASIS_NAME = "project from name"
BASIS_BATCH = "import batch"

_ORGANISM_SHORT = {
    "mus musculus": "mouse", "mouse": "mouse", "mm": "mouse",
    "homo sapiens": "human", "human": "human", "hs": "human",
    "rattus norvegicus": "rat", "rat": "rat",
    "macaca mulatta": "macaque", "macaca fascicularis": "macaque", "macaque": "macaque",
    "callithrix jacchus": "marmoset", "marmoset": "marmoset",
}

# Words that end the project part of a dataset / file name.
_NAME_STOP = {
    "multi", "group", "time", "series", "ts", "module", "modules", "go", "kegg",
    "de", "result", "results", "cluster", "clusters", "final", "seqviewer",
    "coexpression", "cross",
}
_PROJECT_RE = re.compile(r"^(19|20)\d{2}-[a-z0-9]")
_PUBLIC_RE = re.compile(r"^gse\d+$")   # public data: GSE<number>-<description>-<species>


def organism_short(organism: str) -> str:
    text = str(organism or "").strip()
    return _ORGANISM_SHORT.get(text.lower(), text.lower())


def _as_project(parts: List[str]) -> str:
    """Join lower-case name parts into a project name if they follow a run folder rule."""
    if len(parts) >= 2 and _PUBLIC_RE.match(parts[0]):
        return "-".join(["GSE" + parts[0][3:]] + parts[1:])
    project = "-".join(parts)
    # a lab run: year, then initials / assay — "2026-05-01" alone is a date, not a run
    if (len(parts) >= 3 and _PROJECT_RE.match(project)
            and any(c.isalpha() for c in "".join(parts[1:]))):
        return project
    return ""


def project_from_name(name: str) -> str:
    """Project name if ``name`` starts with a pipeline run folder name.

    Run folders are named ``YYYY-MM-initials-[organism-]type`` (older runs
    ``YYYY-initials-organism-type``; public data ``GSE<number>-<description>-
    <species>``). The pipeline writes pairwise results as ``<folder>_<rest>``
    and the other results with every ``-`` turned into ``_``.

    ``"2026-05-abc-rna Multi-Group"`` → ``"2026-05-abc-rna"``;
    ``"2026-05-abc-rna_6H_vs_Ctrl_DE.parquet"`` → ``"2026-05-abc-rna"``;
    ``"2026_05_abc_rna_Multi_Group.parquet"`` → ``"2026-05-abc-rna"``;
    ``"GSE000001-demo-mouse_A_vs_B_DE.parquet"`` → ``"GSE000001-demo-mouse"``;
    ``"6H vs Ctrl DE"`` → ``""``.
    """
    text = str(name or "").strip()
    if not text:
        return ""
    text = re.sub(r"\.(parquet|csv|tsv|txt|xlsx?|json)$", "", text, flags=re.I)
    text = text.split()[0].lower()
    # "<folder>_<rest>": the folder part before the first "_" is the whole project
    if "_" in text:
        project = _as_project([p for p in text.split("_", 1)[0].split("-") if p])
        if project:
            return project
    # otherwise the project ends at the first result-type word
    kept: List[str] = []
    for part in (p for p in re.split(r"[-_]", text) if p):
        if part in _NAME_STOP:
            break
        kept.append(part)
    return _as_project(kept)


def assay_of(meta: PreloadedDatasetMetadata) -> str:
    if meta.dataset_type == DatasetType.ATAC_SEQ:
        return "atac"
    tags = {str(t).strip().lower() for t in (meta.tags or [])}
    if "atac" in tags or "atac-seq" in tags:
        return "atac"
    return "rna"


def contrast_of(meta: PreloadedDatasetMetadata) -> Optional[Tuple[str, str]]:
    if meta.contrast_case and meta.contrast_control:
        return meta.contrast_case, meta.contrast_control
    if meta.dataset_type not in CONTRAST_TYPES:
        return None
    for text in (meta.experiment_condition, meta.alias, meta.original_filename):
        parsed = parse_contrast(str(text or ""))
        if parsed:
            return parsed
    return None


_TP_NUM_UNIT = re.compile(r"(\d+(?:\.\d+)?)(h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks)", re.I)
_TP_UNIT_NUM = re.compile(r"(h|d|day|w|wk)(\d+(?:\.\d+)?)", re.I)


def timepoint_from_label(label: str) -> str:
    """``"6H"`` → ``"6h"``, ``"Acute_D1"`` → ``"1d"``, ``"Chronic_24h"`` → ``"24h"``."""
    for token in re.split(r"[-_\s]+", str(label or "")):
        m = _TP_NUM_UNIT.fullmatch(token)
        if m:
            return f"{m.group(1)}{m.group(2)[0].lower()}"
        m = _TP_UNIT_NUM.fullmatch(token)
        if m:
            return f"{m.group(2)}{m.group(1)[0].lower()}"
    return ""


def _import_day(meta: PreloadedDatasetMetadata) -> str:
    return str(meta.import_date or "")[:10] or "unknown-date"


def _condition_labels(meta: PreloadedDatasetMetadata) -> set:
    text = " ".join([meta.experiment_condition or "", " ".join(map(str, meta.tags or []))])
    return {t.upper() for t in re.split(r"[\s/,;|]+", text) if t}


def suggest_experiments(metas: Iterable[PreloadedDatasetMetadata]) -> List[Dict[str, str]]:
    """One suggestion row per experiment-type dataset.

    Row keys: ``dataset_id, alias, dataset_type, organism, project_name,
    suggested_project, experiment_id, suggested_experiment_id, contrast_case,
    contrast_control, timepoint, basis``. ``project_name`` / ``experiment_id``
    are the current values; the ``suggested_*`` / contrast / timepoint values
    are proposals (current value when already set).
    """
    metas = [m for m in metas if m.dataset_type in EXPERIMENT_TYPES]

    # 1) base group per dataset: (key, base experiment name, basis)
    groups: Dict[Tuple[str, ...], List[PreloadedDatasetMetadata]] = {}
    group_info: Dict[Tuple[str, ...], Dict[str, str]] = {}
    for meta in metas:
        if meta.experiment_id:
            continue
        project = (meta.project_name or "").strip()
        if project:
            key = ("project", project.lower())
            group_info.setdefault(key, {"base": project, "basis": BASIS_PROJECT, "project": project})
        else:
            key = ("batch", _import_day(meta), organism_short(meta.organism))
            group_info.setdefault(key, {"base": "", "basis": BASIS_BATCH, "project": ""})
        groups.setdefault(key, []).append(meta)

    # a batch takes the project name of its members when they agree on one
    for key, members in groups.items():
        if key[0] != "batch":
            continue
        names = {project_from_name(m.alias) or project_from_name(m.original_filename)
                 for m in members} - {""}
        info = group_info[key]
        if len(names) == 1:
            info["project"] = names.pop()
            info["base"] = info["project"]
            info["basis"] = f"{BASIS_BATCH} + {BASIS_NAME}"
        else:
            organism = key[2] or "unknown"
            info["base"] = f"{key[1]}_{organism}"

    # 2) split each group by assay, then by control label
    assigned: Dict[str, str] = {}
    for key, members in groups.items():
        base = group_info[key]["base"]
        assays = sorted({assay_of(m) for m in members})
        for assay in assays:
            sub = [m for m in members if assay_of(m) == assay]
            prefix = base if len(assays) == 1 else f"{base}/{assay}"
            controls: Dict[str, str] = {}
            for m in sub:
                parsed = contrast_of(m)
                if parsed:
                    controls.setdefault(parsed[1].upper(), parsed[1])
            if len(controls) <= 1:
                for m in sub:
                    assigned[m.dataset_id] = prefix
                continue
            for m in sub:
                parsed = contrast_of(m)
                if parsed:
                    label = controls[parsed[1].upper()]
                else:   # multi-group: the control listed in its conditions
                    hits = [c for c in controls if c in _condition_labels(m)]
                    label = controls[hits[0]] if len(hits) == 1 else ""
                assigned[m.dataset_id] = f"{prefix}/{label}" if label else prefix

    rows: List[Dict[str, str]] = []
    for meta in metas:
        parsed = contrast_of(meta)
        case, control = (parsed or ("", ""))
        if meta.experiment_id:
            suggested_exp, basis = meta.experiment_id, BASIS_EXISTING
            suggested_project = meta.project_name
        else:
            key = next(k for k, ms in groups.items() if meta in ms)
            info = group_info[key]
            suggested_exp, basis = assigned.get(meta.dataset_id, info["base"]), info["basis"]
            suggested_project = meta.project_name or info["project"]
        rows.append({
            "dataset_id": meta.dataset_id,
            "alias": meta.alias,
            "dataset_type": meta.dataset_type.value,
            "organism": meta.organism,
            "project_name": meta.project_name,
            "suggested_project": suggested_project,
            "experiment_id": meta.experiment_id,
            "suggested_experiment_id": suggested_exp,
            "contrast_case": meta.contrast_case or case,
            "contrast_control": meta.contrast_control or control,
            "timepoint": meta.timepoint or timepoint_from_label(case),
            "basis": basis,
        })
    rows.sort(key=lambda r: (r["suggested_experiment_id"].lower(), r["dataset_type"],
                             r["alias"].lower()))
    return rows


ANNOTATION_FIELDS = {
    # suggestion row key -> metadata attribute
    "suggested_project": "project_name",
    "suggested_experiment_id": "experiment_id",
    "contrast_case": "contrast_case",
    "contrast_control": "contrast_control",
    "timepoint": "timepoint",
}


def apply_annotations(metas: Sequence[PreloadedDatasetMetadata],
                      rows: Iterable[Dict[str, str]]) -> List[str]:
    """Write confirmed suggestion rows onto the metadata objects (in memory).

    Empty values never overwrite existing ones. Returns the changed dataset IDs;
    the caller saves (``DatabaseManager._save_metadata``).
    """
    by_id = {m.dataset_id: m for m in metas}
    changed: List[str] = []
    for row in rows:
        meta = by_id.get(row.get("dataset_id", ""))
        if meta is None:
            continue
        touched = False
        for key, attr in ANNOTATION_FIELDS.items():
            value = str(row.get(key) or "").strip()
            if value and getattr(meta, attr) != value:
                setattr(meta, attr, value)
                touched = True
        if touched:
            changed.append(meta.dataset_id)
    return changed


def missing_fields(meta: PreloadedDatasetMetadata) -> List[str]:
    """Key fields for meta-analysis that are empty: organism, contrast, experiment_id."""
    if meta.dataset_type not in EXPERIMENT_TYPES:
        return []
    missing = []
    if not meta.organism:
        missing.append("organism")
    if meta.dataset_type in CONTRAST_TYPES and not contrast_of(meta):
        missing.append("contrast")
    if not meta.experiment_id:
        missing.append("experiment_id")
    return missing
