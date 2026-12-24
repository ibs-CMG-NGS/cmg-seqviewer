"""Headless access to the pre-loaded dataset database.

The GUI's DatabaseManager already owns import/search/load/export. This service
adds a JSON-friendly, Qt-free facade for the CLI (and later MCP) without
duplicating database logic.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from models.data_models import Dataset, PreloadedDatasetMetadata
from utils.database_manager import DatabaseManager


#: Metadata the user may change: the fields of the GUI's Edit Metadata dialog.
TEXT_FIELDS = ("alias", "experiment_condition", "cell_type", "organism", "tissue", "timepoint",
               "contrast_case", "contrast_control", "project_name", "experiment_id",
               "genome_build", "notes")
LIST_FIELDS = ("researcher", "tags")
COUNT_FIELDS = ("n_case", "n_control")          # whole numbers; 0 = not known


class DatabaseService:
    def __init__(
        self,
        database_dir: Optional[str | Path] = None,
        logger: Optional[logging.Logger] = None,
    ):
        self.logger = logger or logging.getLogger(__name__)
        self.db = DatabaseManager(
            database_dir=Path(database_dir) if database_dir else None
        )

    @staticmethod
    def metadata_dict(meta: PreloadedDatasetMetadata) -> Dict[str, Any]:
        return meta.to_dict()

    def list(
        self,
        query: str = "",
        cell_type: str = "",
        organism: str = "",
        dataset_type: str = "",
        researcher: str = "",
        tags: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        metas = self.db.search_datasets(
            query=query,
            cell_type=cell_type,
            organism=organism,
            dataset_type=dataset_type,
            researcher=researcher,
            tags=tags,
        )
        return [self.metadata_dict(meta) for meta in metas]

    def get_metadata(self, dataset_id: str) -> Dict[str, Any]:
        meta = self.db.get_metadata(dataset_id)
        if meta is None:
            raise ValueError(f"Dataset not found: {dataset_id}")
        return self.metadata_dict(meta)

    def edit(self, dataset_ids: Sequence[str], values: Mapping[str, Any],
             clear: Iterable[str] = (), add_to_lists: bool = False,
             apply: bool = False) -> List[Dict[str, Any]]:
        """Change metadata fields; returns every change as old → new, one row per dataset.

        Only the given fields change, and an empty value never overwrites: name a field in
        ``clear`` to empty it. ``add_to_lists`` appends to researcher/tags instead of
        replacing them. Nothing is saved unless ``apply``.
        """
        clear = tuple(clear)
        unknown = [f for f in (*values, *clear) if f not in TEXT_FIELDS + LIST_FIELDS + COUNT_FIELDS]
        if unknown:
            raise ValueError(f"not editable: {', '.join(unknown)}")
        new: Dict[str, Any] = {}
        for name, value in values.items():
            if name in LIST_FIELDS:
                items = value.split(",") if isinstance(value, str) else (value or [])
                value = list(dict.fromkeys(v.strip() for v in items if v.strip()))
            elif name in COUNT_FIELDS:
                if value not in (None, "") and not str(value).strip().isdigit():
                    raise ValueError(f"{name}: a whole number is needed, got {value!r}")
                value = int(value or 0)
            else:
                value = str(value or "").strip()
            if value:
                new[name] = value
        both = [f for f in clear if f in new]
        if both:
            raise ValueError(f"both set and cleared: {', '.join(both)}")
        if "alias" in clear:
            raise ValueError("alias cannot be empty")
        if not new and not clear:
            raise ValueError("nothing to change: give at least one field")

        metas = []
        for dataset_id in dataset_ids:                # all must exist before any changes
            meta = self.db.get_metadata(dataset_id)
            if meta is None:
                raise ValueError(f"Dataset not found: {dataset_id}")
            if meta not in metas:
                metas.append(meta)
        if "alias" in new and len(metas) > 1:
            raise ValueError("alias can be set for one dataset at a time")

        rows, changed = [], False
        for meta in metas:
            changes = {}
            for name in (*new, *clear):
                old = getattr(meta, name)
                empty = [] if name in LIST_FIELDS else 0 if name in COUNT_FIELDS else ""
                value = new.get(name, empty)
                if name in LIST_FIELDS and add_to_lists and name in new:
                    value = list(old) + [v for v in value if v not in old]
                if value != old:
                    changes[name] = {"old": old, "new": value}
            rows.append({"dataset_id": meta.dataset_id, "alias": meta.alias, "changes": changes})
            if apply:
                for name, change in changes.items():
                    setattr(meta, name, change["new"])
                    changed = True
        if changed:
            self.db._save_metadata()
        return rows

    def load(self, dataset_id: str) -> Dataset:
        dataset = self.db.load_dataset(dataset_id)
        if dataset is None:
            raise ValueError(f"Dataset could not be loaded: {dataset_id}")
        from services.meta_recipe import stored_view
        return stored_view(dataset)

    def describe(self, dataset_id: str, include_schema: bool = True) -> Dict[str, Any]:
        from services.dataset_service import DatasetService

        out = self.get_metadata(dataset_id)
        if include_schema:
            try:
                dataset = self.load(dataset_id)
                schema = DatasetService(self.logger).describe(dataset)
                schema.pop("file", None)
                out["schema"] = schema
            except Exception as exc:  # noqa: BLE001 — metadata remains useful
                out["load_error"] = str(exc)
        return out
