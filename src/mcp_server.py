"""CMG-SeqViewer MCP server (v1, stdio) — read-only tool layer.

The `mcp` SDK is an optional extra; the tool service itself can be imported and
tested without it. Run with::

    cmg-seqviewer-mcp

Privacy defaults: schema_only, no row values, no images, no writes. A workspace
`.cmg-mcp-policy.json` can opt into aggregate/preview/images/write.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from models.data_models import Dataset, DatasetType, FilterCriteria, FilterMode
from services.analysis_service import AnalysisService
from services.database_service import DatabaseService
from services.dataset_service import DatasetService
from services.enrichment_service import EnrichmentService
from services.expression_summary_service import ExpressionSummaryService
from services.filter_service import FilterService
from services.help_service import HelpService
from services.integration_service import IntegrationService
from services.meta_analysis_service import (
    MetaAnalysisError,
    MetaAnalysisService,
    result_payload,
    select_term_ids,
)
from services.plot_service import PlotService
from utils.enrichment_analyzer import EnrichmentError

SCHEMA_VERSION = "1.0"
_TYPE_HINTS = {
    "atac": DatasetType.ATAC_SEQ,
    "atac_seq": DatasetType.ATAC_SEQ,
    "differential_expression": DatasetType.DIFFERENTIAL_EXPRESSION,
    "go_analysis": DatasetType.GO_ANALYSIS,
    "multi_group": DatasetType.MULTI_GROUP,
    "multi_omics": DatasetType.MULTI_OMICS,
    "composition": DatasetType.COMPOSITION,
    "expression_summary": DatasetType.EXPRESSION_SUMMARY,
    "expression_distribution": DatasetType.EXPRESSION_DISTRIBUTION,
    "chromvar": DatasetType.CHROMVAR_DIFF_TF,
    "chromvar_diff_tf": DatasetType.CHROMVAR_DIFF_TF,
    "motif": DatasetType.MOTIF_ENRICHMENT,
    "motif_enrichment": DatasetType.MOTIF_ENRICHMENT,
    "footprint": DatasetType.TF_FOOTPRINT,
    "tf_footprint": DatasetType.TF_FOOTPRINT,
}
_POLICIES = ("schema_only", "aggregate", "preview")


class ToolError(Exception):
    def __init__(self, code: str, message: str, hint: str = ""):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint

    def to_dict(self) -> dict:
        return {"error_code": self.code, "message": self.message, "hint": self.hint}


def _tool_error(fn: Callable):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ToolError as exc:
            return exc.to_dict()
        except EnrichmentError as exc:
            return {
                "error_code": f"ENRICHMENT_{exc.kind.value.upper()}",
                "message": exc.message,
                "hint": "",
            }
        except FileNotFoundError as exc:
            return {"error_code": "FILE_NOT_FOUND", "message": str(exc), "hint": ""}
        except ValueError as exc:
            return {"error_code": "BAD_ARGUMENT", "message": str(exc), "hint": ""}
        except Exception as exc:  # noqa: BLE001 — MCP boundary: structured error
            return {"error_code": "INTERNAL_ERROR", "message": str(exc), "hint": ""}

    return wrapper


@dataclass
class MCPPolicy:
    data_policy: str = "schema_only"
    allow_row_preview: bool = False
    allow_images: bool = False
    allow_write: bool = False
    allow_network: bool = False
    allow_database: bool = False
    max_preview_rows: int = 20
    workspace_root: Path = field(default_factory=Path.cwd)
    audit_log: Optional[Path] = field(
        default_factory=lambda: Path.home() / ".cmg-seqviewer" / "mcp_audit.jsonl"
    )
    enabled: bool = True

    def __post_init__(self):
        self.workspace_root = Path(self.workspace_root).resolve()
        if self.data_policy not in _POLICIES:
            raise ValueError(
                f"data_policy must be one of {_POLICIES}, got {self.data_policy!r}"
            )
        if self.data_policy == "preview":
            self.allow_row_preview = True
        if self.allow_row_preview and self.data_policy != "preview":
            raise ValueError("allow_row_preview requires data_policy='preview'")
        self.max_preview_rows = max(0, min(int(self.max_preview_rows), 100))

    @classmethod
    def from_file(
        cls, workspace_root: str | Path, path: Optional[str | Path] = None
    ) -> "MCPPolicy":
        root = Path(workspace_root).resolve()
        policy_path = Path(path) if path else root / ".cmg-mcp-policy.json"
        data: Dict[str, Any] = {}
        if policy_path.exists():
            data = json.loads(policy_path.read_text(encoding="utf-8"))
        data["workspace_root"] = root
        return cls(**data)

    def resolve_path(self, value: str | Path, *, write: bool = False) -> Path:
        if not self.enabled:
            raise ToolError("MCP_DISABLED", "MCP is disabled by policy.")
        if write and not self.allow_write:
            raise ToolError(
                "WRITE_DENIED",
                "Writing is disabled by policy.",
                "Set allow_write=true in .cmg-mcp-policy.json.",
            )
        path = Path(value)
        resolved = (
            (self.workspace_root / path).resolve()
            if not path.is_absolute()
            else path.resolve()
        )
        try:
            resolved.relative_to(self.workspace_root)
        except ValueError:
            raise ToolError(
                "PATH_OUTSIDE_WORKSPACE",
                "Path is outside the configured workspace.",
                f"Workspace root: {self.workspace_root}",
            ) from None
        return resolved


class DatasetRegistry:
    def __init__(self):
        self._items: Dict[str, Dataset] = {}
        self._sources: Dict[str, str] = {}

    def add(self, dataset: Dataset, source: str) -> str:
        handle = str(uuid.uuid4())
        self._items[handle] = dataset
        self._sources[handle] = source
        return handle

    def get(self, handle: str) -> Dataset:
        dataset = self._items.get(handle)
        if dataset is None:
            raise ToolError("UNKNOWN_HANDLE", f"Unknown dataset handle: {handle}")
        return dataset

    def source(self, handle: str) -> str:
        return self._sources.get(handle, "")

    def list(self) -> list[dict]:
        return [
            {
                "handle": handle,
                "name": ds.name,
                "dataset_type": ds.dataset_type.value,
                "rows": int(len(ds.dataframe)) if ds.dataframe is not None else 0,
            }
            for handle, ds in self._items.items()
        ]

    def close(self, handle: str) -> None:
        self._items.pop(handle, None)
        self._sources.pop(handle, None)


class MCPToolService:
    def __init__(
        self,
        policy: Optional[MCPPolicy] = None,
        registry: Optional[DatasetRegistry] = None,
        logger: Optional[logging.Logger] = None,
        database_dir: Optional[str | Path] = None,
    ):
        self.policy = policy or MCPPolicy()
        self.registry = registry or DatasetRegistry()
        self.logger = logger or logging.getLogger(__name__)
        self.datasets = DatasetService(self.logger)
        self.filters = FilterService(self.logger)
        self.analysis = AnalysisService(self.logger)
        self.enrichment = EnrichmentService(logger=self.logger)
        self.expression = ExpressionSummaryService(self.logger)
        self.plots = PlotService(self.logger)
        self.help = HelpService()
        self.meta = MetaAnalysisService(self.logger)
        self._database_dir = database_dir
        self._database: Optional[DatabaseService] = None

    # ── Helpers ──────────────────────────────────────────────────────────
    def _base(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "data_policy": self.policy.data_policy,
        }

    def _audit(self, tool: str, handle: str = "", response: Any = None) -> None:
        if not self.policy.audit_log:
            return
        try:
            path = Path(self.policy.audit_log)
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "tool": tool,
                "dataset_hash": (
                    hashlib.sha256(handle.encode()).hexdigest()[:16] if handle else ""
                ),
                "data_policy": self.policy.data_policy,
                "response_bytes": len(
                    json.dumps(response, default=str).encode("utf-8")
                ),
            }
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception:
            self.logger.debug("MCP audit log write failed", exc_info=True)

    def _relative_path(self, value: str) -> Optional[str]:
        try:
            return str(Path(value).resolve().relative_to(self.policy.workspace_root))
        except (ValueError, OSError):
            return None

    def _redact_paths(self, value: Any) -> Any:
        if isinstance(value, dict):
            out = {}
            for key, item in value.items():
                if key in ("file", "file_path") and isinstance(item, str):
                    relative = self._relative_path(item)
                    if relative is not None:
                        out[key] = relative
                elif key == "path":
                    continue
                else:
                    out[key] = self._redact_paths(item)
            return out
        if isinstance(value, list):
            return [self._redact_paths(item) for item in value]
        return value

    def _describe(self, dataset: Dataset, handle: str) -> dict:
        info = self.datasets.describe(dataset)
        info.pop("file", None)
        df = dataset.dataframe
        info["dtypes"] = (
            {str(c): str(dtype) for c, dtype in df.dtypes.items()}
            if df is not None
            else {}
        )
        summary = self.datasets.summary(dataset)
        if self.policy.data_policy == "schema_only":
            # database-loaded datasets carry project / experiment labels (P3)
            for key in self._DB_IDENTIFYING_FIELDS:
                summary.pop(key, None)
            self._withhold_input_names(summary)
        info["metadata"] = self._redact_paths(summary)
        info.update(self._base())
        info["handle"] = handle
        return info

    # "collection": the sync record keeps a copy of the collection's field values
    _DB_IDENTIFYING_FIELDS = ("researcher", "notes", "project_name", "experiment_id",
                              "accession", "samples_case", "samples_control",
                              "subjects_case", "subjects_control", "samples", "subjects",
                              "collection")

    @staticmethod
    def _withhold_input_names(meta: dict) -> None:
        """schema_only: a stored meta result names its input datasets (P5b) —
        keep only counts."""
        recipe = meta.get("analysis_recipe")
        if isinstance(recipe, dict) and recipe:
            meta["analysis_recipe"] = {
                "kind": recipe.get("kind"), "level": recipe.get("level"),
                "recipe_version": recipe.get("recipe_version"),
                "n_inputs": len(recipe.get("inputs") or []),
                "params": {k: v for k, v in (recipe.get("params") or {}).items()
                           if k != "term_ids"},
            }
        for key in ("dataset_names", "safe_names"):
            if key in meta:
                meta[key] = len(meta[key] or [])
        if isinstance(meta.get("meta_recipe"), dict):
            meta["meta_recipe"] = {k: v for k, v in meta["meta_recipe"].items()
                                   if k != "representatives"}

    def _require_database(self) -> DatabaseService:
        if not self.policy.allow_database:
            raise ToolError(
                "DATABASE_DENIED",
                "Local database access is disabled by policy.",
                "Set allow_database=true in .cmg-mcp-policy.json. This exposes "
                "every dataset already imported into the app's local database "
                "on this machine, not just the current workspace.",
            )
        if self._database is None:
            self._database = DatabaseService(
                database_dir=self._database_dir, logger=self.logger
            )
        return self._database

    def _redact_db_metadata(self, meta: dict) -> dict:
        out = dict(meta)
        # DB file_path is a bare filename inside the database's own datasets/
        # dir, not a workspace path — _redact_paths' relative-to-workspace
        # check isn't reliable for it (a bare name can coincidentally resolve
        # under the workspace if the process cwd happens to match), so drop
        # it unconditionally rather than depend on that heuristic.
        out.pop("file_path", None)
        if self.policy.data_policy == "schema_only":
            for key in self._DB_IDENTIFYING_FIELDS:
                out.pop(key, None)
            self._withhold_input_names(out)
        return self._redact_paths(out)

    # ── Tools ────────────────────────────────────────────────────────────
    @_tool_error
    def list_datasets(self) -> dict:
        out = self._base()
        out["datasets"] = self.registry.list()
        self._audit("list_datasets", response=out)
        return out

    @_tool_error
    def load_dataset(
        self, path: str, type_hint: Optional[str] = None, name: Optional[str] = None
    ) -> dict:
        resolved = self.policy.resolve_path(path)
        hint = _TYPE_HINTS.get(type_hint) if type_hint else None
        if type_hint and hint is None:
            raise ToolError("BAD_TYPE", f"Unknown type_hint: {type_hint}")
        dataset = self.datasets.load(resolved, hint, name=name)
        handle = self.registry.add(dataset, str(resolved))
        out = self._describe(dataset, handle)
        self._audit("load_dataset", handle, out)
        return out

    @_tool_error
    def describe_dataset(self, handle: str) -> dict:
        dataset = self.registry.get(handle)
        out = self._describe(dataset, handle)
        self._audit("describe_dataset", handle, out)
        return out

    @_tool_error
    def summarize_dataset(self, handle: str) -> dict:
        dataset = self.registry.get(handle)
        out = self._base()
        out["handle"] = handle
        out["summary"] = self._redact_paths(self.datasets.summary(dataset))
        self._audit("summarize_dataset", handle, out)
        return out

    @_tool_error
    def filter_dataset(
        self, handle: str, mode: str = "statistical", criteria: Optional[dict] = None
    ) -> dict:
        dataset = self.registry.get(handle)
        raw = dict(criteria or {})
        try:
            filter_mode = FilterMode(mode)
        except ValueError:
            raise ToolError("BAD_FILTER_MODE", f"Unknown filter mode: {mode}") from None
        if "mode" in raw:
            raw.pop("mode")
        allowed = {f.name for f in FilterCriteria.__dataclass_fields__.values()} - {
            "mode"
        }
        unknown = set(raw) - allowed
        if unknown:
            raise ToolError("BAD_FILTER_KEY", f"Unknown filter keys: {sorted(unknown)}")
        filtered = self.filters.filter(dataset, FilterCriteria(mode=filter_mode, **raw))
        if filtered is None:
            raise ToolError("FILTER_EMPTY", "Filter produced no result.")
        child = Dataset(
            f"{dataset.name} [filtered]",
            dataset.dataset_type,
            file_path=dataset.file_path,
            dataframe=filtered,
            metadata=dict(dataset.metadata),
        )
        child_handle = self.registry.add(child, self.registry.source(handle))
        out = self._describe(child, child_handle)
        out["parent_handle"] = handle
        out["rows_before"] = (
            int(len(dataset.dataframe)) if dataset.dataframe is not None else 0
        )
        out["rows_after"] = int(len(filtered))
        self._audit("filter_dataset", handle, out)
        return out

    @_tool_error
    def compare_datasets(
        self,
        handles: list[str],
        gene_list: Optional[list[str]] = None,
        adj_pvalue_cutoff: float = 0.05,
        log2fc_cutoff: float = 1.0,
        include_genes: bool = False,
        include_table: bool = False,
        table_limit: int = 50,
    ) -> dict:
        if len(handles) < 2:
            raise ToolError(
                "TOO_FEW_DATASETS", "At least 2 dataset handles are required."
            )
        datasets = [self.registry.get(handle) for handle in handles]
        if include_genes and self.policy.data_policy not in ("aggregate", "preview"):
            raise ToolError(
                "GENE_LIST_DENIED",
                "Gene lists require aggregate or preview data policy.",
                "Set data_policy=aggregate (or preview) in .cmg-mcp-policy.json.",
            )
        if include_table and self.policy.data_policy != "preview":
            raise ToolError(
                "TABLE_DENIED",
                "Comparison tables require preview data policy.",
                "Set data_policy=preview in .cmg-mcp-policy.json.",
            )
        result = self.analysis.compare_datasets(
            datasets,
            gene_list=gene_list,
            adj_pvalue_cutoff=adj_pvalue_cutoff,
            log2fc_cutoff=log2fc_cutoff,
        )
        out = self._base()
        out["handles"] = list(handles)
        if result.comparison_table is not None:
            # Gene + per-dataset log2FC/adj.pval columns — not a standard dataset
            # type, so it is UNKNOWN: usable by query_rows/export_table/filter.
            comparison = Dataset(
                name="Comparison: " + " vs ".join(d.name for d in datasets),
                dataset_type=DatasetType.UNKNOWN,
                dataframe=result.comparison_table.copy(),
                metadata=dict(result.metadata or {}),
            )
            out["result_handle"] = self.registry.add(comparison, "comparison")
        out.update(
            self.analysis.result_to_dict(
                result,
                include_table=include_table,
                table_limit=max(0, min(int(table_limit), 100)),
                include_genes=include_genes,
            )
        )
        self._audit("compare_datasets", handles[0], out)
        return out

    def _meta_inputs(self, handles: list[str], include_names: bool,
                     include_table: bool, minimum: int = 2) -> list[Dataset]:
        if len(handles) < minimum:
            raise ToolError(
                "TOO_FEW_DATASETS",
                f"At least {minimum} dataset handle{'s are' if minimum > 1 else ' is'} required.",
            )
        if include_names and self.policy.data_policy not in ("aggregate", "preview"):
            raise ToolError(
                "GENE_LIST_DENIED",
                "Gene/term names require aggregate or preview data policy.",
                "Set data_policy=aggregate (or preview) in .cmg-mcp-policy.json.",
            )
        if include_table and self.policy.data_policy != "preview":
            raise ToolError(
                "TABLE_DENIED",
                "Meta-analysis tables require preview data policy.",
                "Set data_policy=preview in .cmg-mcp-policy.json.",
            )
        return [self.registry.get(handle) for handle in handles]

    def _handle_names(self, handles: Optional[list[str]]) -> Optional[list[str]]:
        if not handles:
            return None
        return [self.registry.get(h).name for h in handles]

    def _weighting(self, by_size: bool, sizes: Optional[dict[str, list[int]]]) -> dict:
        """Stouffer weighting of the meta tools; ``sizes`` is keyed by handle."""
        return {"stouffer_weights": "sample_size" if by_size or sizes else "equal",
                "sample_sizes": {self.registry.get(h).name: c for h, c in (sizes or {}).items()}}

    def _meta_response(self, tool: str, handles: list[str], result, fdr_max: float,
                       top_n: int, include_names: bool, include_table: bool,
                       table_limit: int) -> dict:
        out = self._base()
        out["handles"] = list(handles)
        out["result_handle"] = self.registry.add(result.to_dataset(), "meta")
        out.update(
            result_payload(
                result,
                fdr_max=fdr_max,
                top_n=max(0, min(int(top_n), 100)),
                include_names=include_names,
                include_table=include_table,
                table_limit=max(0, min(int(table_limit), 100)),
            )
        )
        self._audit(tool, handles[0], out)
        return out

    @_tool_error
    def meta_genes(
        self,
        handles: list[str],
        log2fc_min: float = 0.0,
        adj_pvalue_max: float = 1.0,
        common_only: bool = False,
        include_unique: bool = True,
        cross_species: bool = False,
        fdr_max: float = 0.05,
        top_n: int = 20,
        include_genes: bool = False,
        include_table: bool = False,
        table_limit: int = 50,
        representatives: Optional[list[str]] = None,
        random_effects: str = "DL",
        ci: str = "wald",
        prediction_interval: bool = False,
        sample_sizes: Optional[dict[str, list[int]]] = None,
        weight_by_sample_size: bool = False,
    ) -> dict:
        """Gene-level meta-analysis across >=2 DE handles (same as GUI Analysis >
        Meta-analysis, Genes). Every gene the datasets measured is combined with
        Fisher, Stouffer and random-effects, and the meta FDR is over all of them;
        log2fc_min / adj_pvalue_max (default 0 / 1: every gene) only choose which
        genes are listed (a gene passing in any dataset). Handles sharing a
        recorded experiment_id count as one experiment: the one listed in
        representatives (handles) is used, else the first.
        random_effects: DL or REML; ci: wald, hksj or hksj_mod (Hartung-Knapp: better
        with 2-5 studies). weight_by_sample_size weights Stouffer by the case/control
        counts in the metadata, or by sample_sizes {handle: [case, control]}.
        """
        datasets = self._meta_inputs(handles, include_genes, include_table)
        try:
            result = self.meta.gene_meta(
                datasets,
                log2fc_min=log2fc_min,
                adj_pvalue_max=adj_pvalue_max,
                common_only=common_only,
                include_unique=include_unique,
                cross_species=cross_species,
                representatives=self._handle_names(representatives),
                tau2_method=random_effects, ci_method=ci,
                prediction_interval=prediction_interval,
                **self._weighting(weight_by_sample_size, sample_sizes),
            )
        except ValueError as exc:
            raise ToolError("BAD_OPTION", str(exc)) from None
        except MetaAnalysisError as exc:
            raise ToolError("META_ANALYSIS", f"{exc.title}: {exc.text}") from None
        return self._meta_response(
            "meta_genes", handles, result, fdr_max, top_n, include_genes,
            include_table, table_limit,
        )

    @_tool_error
    def integrate_rna_atac(
        self,
        rna_handle: str,
        atac_handle: str,
        method: str = "nearest_gene",
        tss_window: int = 2000,
        rna_padj: float = 0.05,
        rna_log2fc: float = 1.0,
        atac_padj: float = 0.05,
        atac_log2fc: float = 1.0,
        association: bool = True,
    ) -> dict:
        """Join a DE and an ATAC-seq DA handle by gene (same as GUI Analysis > Integrate
        RNA + ATAC) and test whether DEGs have DA peaks more often than chance (GUI DA-DEG
        Association). method: nearest_gene or promoter_only (peaks within tss_window bp).
        """
        from services.da_deg_association import associate
        rna, atac = self.registry.get(rna_handle), self.registry.get(atac_handle)
        for ds, wanted in ((rna, DatasetType.DIFFERENTIAL_EXPRESSION),
                           (atac, DatasetType.ATAC_SEQ)):
            if ds.dataset_type != wanted:
                raise ToolError("WRONG_TYPE",
                                f"Expected {wanted.value}, got {ds.dataset_type.value}.")
        options = dict(method=method, tss_window=tss_window, rna_padj=rna_padj,
                       rna_lfc=rna_log2fc, atac_padj=atac_padj, atac_lfc=atac_log2fc)
        try:
            result = IntegrationService(self.logger).integrate(rna, atac, **options)
            tests = associate(rna, atac, **options).to_dict() if association else None
        except ValueError as exc:
            raise ToolError("INTEGRATION", str(exc)) from None
        out = self._base()
        out.update({
            "handles": [rna_handle, atac_handle],
            "result_handle": self.registry.add(result.dataset, "integration"),
            "method_used": result.method_used, "genes": len(result.table),
            "shared_genes": result.shared_genes, "concordance": result.counts,
            "notices": list(result.notices)})
        if tests:
            out["notices"] += [n for n in tests.pop("notices") if n not in out["notices"]]
            tests["settings"] = {k: v for k, v in tests["settings"].items()
                                 if k not in ("rna", "atac")}
            out["association"] = tests
        self._audit("integrate_rna_atac", rna_handle, out)
        return out

    @_tool_error
    def tf_activity(
        self,
        rna_handle: str,
        chromvar_handle: Optional[str] = None,
        motif_up_handle: Optional[str] = None,
        motif_down_handle: Optional[str] = None,
        footprint_handle: Optional[str] = None,
        atac_handle: Optional[str] = None,
        motif_sites_path: Optional[str] = None,
        rna_padj: float = 0.05,
        rna_log2fc: float = 0.5,
        min_base_mean: float = 10.0,
        activity_padj: float = 0.05,
        top_n: int = 20,
        include_tfs: bool = False,
    ) -> dict:
        """TF activity from ATAC-seq next to the TF's expression (same as GUI Analysis > TF
        Activity x Expression). Needs a DE handle and at least one of chromVAR, motif
        enrichment (opened / closed peaks), footprint, or an ATAC-seq handle with a workspace
        table of motif sites (peak_id, motif_id, optional tf, score).
        """
        from services.tf_integration import integrate_tfs, read_sites
        if include_tfs and self.policy.data_policy not in ("aggregate", "preview"):
            raise ToolError("GENE_LIST_DENIED", "TF names require aggregate or preview data policy.",
                            "Set data_policy=aggregate (or preview) in .cmg-mcp-policy.json.")
        handles = {"chromvar": chromvar_handle, "motif_up": motif_up_handle,
                   "motif_down": motif_down_handle, "footprint": footprint_handle,
                   "atac": atac_handle}
        try:
            result = integrate_tfs(
                self.registry.get(rna_handle),
                sites=(read_sites(self.policy.resolve_path(motif_sites_path))
                       if motif_sites_path else None),
                rna_padj=rna_padj, rna_lfc=rna_log2fc, min_base_mean=min_base_mean,
                activity_padj=activity_padj,
                **{k: self.registry.get(h) for k, h in handles.items() if h})
        except (ValueError, KeyError) as exc:
            raise ToolError("TF_ACTIVITY", str(exc)) from None
        report = result.to_dict(min(int(top_n), 100) if include_tfs else 0)
        report["settings"] = {k: v for k, v in report["settings"].items() if not isinstance(v, str)}
        out = self._base()
        out.update({"handles": [h for h in (rna_handle, *handles.values()) if h],
                    "result_handle": self.registry.add(Dataset(
                        name="TF activity", dataset_type=DatasetType.UNKNOWN,
                        dataframe=result.table), "tf"), **report})
        self._audit("tf_activity", rna_handle, out)
        return out

    @_tool_error
    def link_results(
        self,
        handles: list[str],
        labels: Optional[list[str]] = None,
        where: Optional[str] = None,
        common_only: bool = False,
        genes: Optional[list[str]] = None,
        top_n: int = 50,
        include_genes: bool = False,
        include_table: bool = False,
        table_limit: int = 50,
    ) -> dict:
        """Line up results on one gene axis (same as GUI Analysis > Link Results).

        handles: meta_genes result_handle(s), Multi-Group (LRT / time-series padj,
        co-expression module) and DE handles. Columns are label.field: meta.fdr
        (Stouffer FDR), meta.effect, meta.dir (up/down), meta.concordant, meta.k;
        within: padj (or pvalue / r2), module, found (gene listed — time-series and
        module results often list only selected genes); de: log2fc, padj, dir.
        labels default to meta / ts / mod / within / de. where filters genes, e.g.
        'meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3"'.
        Counts by default; gene names need aggregate, rows need preview.
        """
        from services.link_service import LinkError, link_datasets, summary_payload
        datasets = self._meta_inputs(handles, include_genes, include_table, minimum=1)
        if labels is not None and len(labels) != len(handles):
            raise ToolError("BAD_LABELS", "labels must have one entry per handle.")
        try:
            result = link_datasets(datasets, labels, where=where, common_only=common_only,
                                   genes=genes)
        except LinkError as exc:
            raise ToolError("LINK", str(exc)) from None
        out = self._base()
        out["handles"] = list(handles)
        out["result_handle"] = self.registry.add(result.to_dataset(), "link")
        out.update(summary_payload(
            result, include_genes=include_genes, include_table=include_table,
            table_limit=max(0, min(int(table_limit), 100)),
            top_n=max(0, min(int(top_n), 200))))
        self._audit("link_results", handles[0], out)
        return out

    @_tool_error
    def meta_terms(
        self,
        handles: list[str],
        term_ids: Optional[list[str]] = None,
        term_fdr_max: float = 0.05,
        max_terms: int = 500,
        fdr_max: float = 0.05,
        top_n: int = 20,
        include_terms: bool = False,
        include_table: bool = False,
        table_limit: int = 50,
        representatives: Optional[list[str]] = None,
        include_truncated: bool = False,
        sample_sizes: Optional[dict[str, list[int]]] = None,
        weight_by_sample_size: bool = False,
    ) -> dict:
        """Term-level meta-analysis across >=2 GO/KEGG result handles (same as GUI
        Analysis > Meta-analysis, GO/KEGG terms). Without term_ids, uses every term with
        FDR <= term_fdr_max in at least one dataset (up to max_terms). GO lists
        holding only significant terms are left out of the combination unless
        include_truncated; representatives, sample_sizes and weight_by_sample_size work
        as in meta_genes.
        """
        datasets = self._meta_inputs(handles, include_terms, include_table)
        ids = list(term_ids or []) or select_term_ids(
            datasets, fdr_max=term_fdr_max, max_terms=max(1, int(max_terms))
        )
        try:
            result = self.meta.term_meta(
                datasets, ids, representatives=self._handle_names(representatives),
                include_truncated=include_truncated,
                **self._weighting(weight_by_sample_size, sample_sizes))
        except MetaAnalysisError as exc:
            raise ToolError("META_ANALYSIS", f"{exc.title}: {exc.text}") from None
        if not term_ids:
            result.recipe["term_selection"] = {
                "term_fdr_max": term_fdr_max, "max_terms": int(max_terms),
            }
        return self._meta_response(
            "meta_terms", handles, result, fdr_max, top_n, include_terms,
            include_table, table_limit,
        )

    def _check_enrichment_policy(self, include_table: bool) -> None:
        if not self.policy.allow_network:
            raise ToolError(
                "NETWORK_DENIED",
                "Enrichment is disabled by policy.",
                "Set allow_network=true in .cmg-mcp-policy.json.",
            )
        if self.policy.data_policy not in ("aggregate", "preview"):
            raise ToolError(
                "ENRICHMENT_POLICY_DENIED",
                "Enrichment results require aggregate or preview data policy.",
                "Set data_policy=aggregate (or preview) in .cmg-mcp-policy.json.",
            )
        if include_table and self.policy.data_policy != "preview":
            raise ToolError(
                "TABLE_DENIED",
                "Enrichment tables require preview data policy.",
                "Set data_policy=preview in .cmg-mcp-policy.json.",
            )

    def _enrichment_response(
        self, result, top_n: int, include_table: bool, extra: dict
    ) -> dict:
        df = result.dataframe
        limit = max(0, min(int(top_n), 100))
        # Same shape the GUI registers (presenter.register_enrichment_result), so
        # plot(go_dot/go_bar), filter_dataset and export_table work on it.
        result_dataset = Dataset(
            name=result.dataset_name or "Enrichment",
            dataset_type=DatasetType.GO_ANALYSIS,
            dataframe=df,
            metadata=dict(result.metadata or {}),
        )
        result_dataset.metadata.setdefault("enrichment_recipe", result.to_recipe_dict())
        result_handle = self.registry.add(result_dataset, "enrichment")
        out = self._base()
        out.update(extra)
        out.update(
            {
                "result_handle": result_handle,
                "dataset_name": result.dataset_name,
                "engine_used": result.engine_used,
                "n_input_genes": result.metadata.get("n_deg"),
                "n_terms": int(len(df)),
                "warnings": list(result.warnings),
                "metadata": self._redact_paths(result.metadata),
            }
        )
        if include_table:
            out["table"] = json.loads(df.head(limit).to_json(orient="records"))
        else:
            out["top_terms"] = json.loads(df.head(limit).to_json(orient="records"))
        return out

    @_tool_error
    def run_enrichment(
        self,
        handle: str,
        direction: str = "TOTAL",
        fc_min: float = 1.0,
        fdr_max: float = 0.05,
        organism: str = "human",
        libraries: Optional[list[str]] = None,
        engine: str = "auto",
        background: Optional[list[str]] = None,
        one_sided: bool = False,
        top_n: int = 20,
        include_table: bool = False,
    ) -> dict:
        from models.enrichment_models import EnrichmentRequest

        self._check_enrichment_policy(include_table)

        dataset = self.registry.get(handle)
        request = EnrichmentRequest(
            source="dataset",
            dataset_name=dataset.name,
            fc_min=fc_min,
            fdr_max=fdr_max,
            direction=direction,
            organism=organism,
            libraries=list(libraries or []),
            engine=engine,
            background=background,
            extra={"one_sided": bool(one_sided)},
        )
        result = self.enrichment.run_dataset(dataset, request)
        out = self._enrichment_response(
            result,
            top_n,
            include_table,
            {
                "handle": handle,
                "direction": direction,
                "organism": organism,
                "libraries": request.libraries or ["BP", "CC", "MF", "KEGG"],
                "engine_requested": engine,
            },
        )
        self._audit("run_enrichment", handle, out)
        return out

    @_tool_error
    def list_modules(self, handle: str, module_column: Optional[str] = None) -> dict:
        """Module list of a Multi-Group handle (GUI: Enrichment → Multi-Group →
        Open Module List). Sizes and patterns are aggregate; top genes need preview."""
        from services import module_service as ms
        dataset = self.registry.get(handle)
        column = module_column or ms.module_column(dataset.dataframe)
        table = ms.module_summary(dataset, column)
        if column is None or table.empty:
            raise ToolError("NO_MODULES", "This dataset has no module / cluster column.",
                            "Pass module_column=..., or use run_enrichment_modules(mode='significant').")
        out = self._base()
        out.update({"handle": handle, "module_column": column, "n_modules": int(len(table))})
        if self.policy.data_policy != "schema_only":
            if self.policy.data_policy != "preview":
                table = table.drop(columns=["top_genes"], errors="ignore")
            out["modules"] = json.loads(table.to_json(orient="records"))
        self._audit("list_modules", handle, out)
        return out

    @_tool_error
    def run_enrichment_modules(
        self,
        handle: str,
        mode: str = "modules",
        modules: Optional[list[str]] = None,
        module_column: Optional[str] = None,
        sig_max: float = 0.05,
        dataset_background: bool = True,
        organism: str = "human",
        libraries: Optional[list[str]] = None,
        engine: str = "auto",
        one_sided: bool = False,
        top_n: int = 20,
        include_table: bool = False,
    ) -> dict:
        """GO/KEGG ORA per module (mode='modules') or on the padj-passing genes
        (mode='significant') of a Multi-Group handle; background = the dataset's
        genes unless dataset_background=false (same as the GUI Multi-Group tab)."""
        from services import module_service as ms
        self._check_enrichment_policy(include_table)
        dataset = self.registry.get(handle)
        if mode == "modules":
            column = module_column or ms.module_column(dataset.dataframe)
            sets = ms.module_gene_sets(dataset, column)
            if not sets:
                raise ToolError("NO_MODULES", "This dataset has no module / cluster column.",
                                "Use mode='significant', or pass module_column.")
            wanted = [str(m) for m in (modules or [])]
            unknown = [m for m in wanted if m not in sets]
            if unknown:
                raise ToolError("UNKNOWN_MODULE", f"Unknown module(s): {', '.join(unknown)}",
                                f"Available: {', '.join(sets)}")
            gene_sets = ({m: sets[m] for m in wanted} if wanted else
                         {m: g for m, g in sets.items() if not ms.is_unassigned(m)})
            label, info = "Module", {"input": "modules", "module_column": column}
        elif mode == "significant":
            column = ms.significance_column(dataset.dataframe)
            genes = ms.significant_genes(dataset, sig_max, column)
            if not genes:
                raise ToolError("NO_INPUT_GENES", f"No gene has {column} <= {sig_max:g}.")
            gene_sets = {f"{column} ≤ {sig_max:g}": genes}
            label, info = "Significant", {"input": "significant",
                                          "significance_column": column, "cutoff": sig_max}
        else:
            raise ToolError("BAD_MODE", f"Unknown mode: {mode}", "Use 'modules' or 'significant'.")
        background = ms.dataset_genes(dataset) if dataset_background else None
        try:
            result = ms.run_set_enrichment(
                gene_sets, dataset_name=dataset.name, organism=organism,
                libraries=libraries or None, engine=engine, background=background,
                one_sided=one_sided, label=label, service=self.enrichment,
                extra_metadata={"source_dataset": dataset.name, **info})
        except ms.SetEnrichmentError as exc:
            raise ToolError("NO_INPUT_GENES", str(exc)) from exc
        out = self._enrichment_response(result, top_n, include_table, {
            "mode": mode, "organism": organism, "engine_requested": engine,
            "sets": result.metadata["set_enrichment"]["sets"],
        })
        self._audit("run_enrichment_modules", handle, out)
        return out

    @_tool_error
    def run_enrichment_paste(
        self,
        gene_list: list[str],
        organism: str = "human",
        libraries: Optional[list[str]] = None,
        engine: str = "auto",
        background: Optional[list[str]] = None,
        one_sided: bool = False,
        top_n: int = 20,
        include_table: bool = False,
    ) -> dict:
        """GO/KEGG ORA on a pasted gene list (no loaded dataset needed)."""
        from models.enrichment_models import EnrichmentRequest

        self._check_enrichment_policy(include_table)

        request = EnrichmentRequest(
            source="paste",
            gene_list=list(gene_list or []),
            organism=organism,
            libraries=list(libraries or []),
            engine=engine,
            background=background,
            extra={"one_sided": bool(one_sided)},
        )
        result = self.enrichment.run_paste(request)
        out = self._enrichment_response(
            result,
            top_n,
            include_table,
            {
                "organism": organism,
                "libraries": request.libraries or ["BP", "CC", "MF", "KEGG"],
                "engine_requested": engine,
            },
        )
        self._audit("run_enrichment_paste", response=out)
        return out

    @_tool_error
    def run_enrichment_meta(
        self,
        handle: str,
        meta_cutoff: float = 0.05,
        meta_direction_required: bool = False,
        prerank: bool = False,
        direction: str = "TOTAL",
        organism: str = "human",
        libraries: Optional[list[str]] = None,
        engine: str = "auto",
        background: Optional[list[str]] = None,
        one_sided: bool = False,
        top_n: int = 20,
        include_table: bool = False,
    ) -> dict:
        """GO/KEGG ORA (or GSEA prerank) on a loaded meta-signature handle.

        The handle must point to a dataset with meta-analysis columns
        (meta_fdr_stouffer, or meta_fdr_fisher for older tables; meta_log2fc_mean,
        symbol), e.g.
        the result_handle of meta_genes or a GUI Meta-analysis: Genes sheet export.
        direction: "UP" / "DOWN" test only the genes whose meta effect goes that
        way, "TOTAL" (default) both together; run UP and DOWN separately to see
        which terms go up and which go down (ignored with prerank).
        """
        from models.enrichment_models import EnrichmentRequest

        self._check_enrichment_policy(include_table)

        dataset = self.registry.get(handle)
        request = EnrichmentRequest(
            source="meta",
            meta_cutoff=meta_cutoff,
            meta_direction_required=bool(meta_direction_required),
            direction=str(direction or "TOTAL").upper(),
            organism=organism,
            libraries=list(libraries or []),
            engine=engine,
            background=background,
            extra={"one_sided": bool(one_sided), "prerank": bool(prerank)},
        )
        result = self.enrichment.run_meta(dataset, request)
        out = self._enrichment_response(
            result,
            top_n,
            include_table,
            {
                "handle": handle,
                "meta_cutoff": meta_cutoff,
                "prerank": bool(prerank),
                "organism": organism,
                "libraries": request.libraries or ["BP", "CC", "MF", "KEGG"],
                "engine_requested": engine,
            },
        )
        self._audit("run_enrichment_meta", handle, out)
        return out

    @_tool_error
    def search_genes(self, handle: str, query: str, limit: int = 20) -> dict:
        """Case-insensitive substring search over gene_id/gene_name (schema-level)."""
        dataset = self.registry.get(handle)
        hits = self.expression.search_genes(dataset, query, limit=limit)
        out = self._base()
        out.update({"handle": handle, "query": query, "genes": hits, "count": len(hits)})
        self._audit("search_genes", handle, out)
        return out

    @_tool_error
    def expression_lookup(
        self,
        handle: str,
        genes: list[str],
        top_n_cell_types: int = 10,
        min_pct_expressing: float = 0.0,
        min_n_cells: float = 0.0,
        top_n: int = 50,
    ) -> dict:
        """Gene x cell-type expression slice for an expression_summary handle.

        Returns per-cell-type mean_expression/pct_expressing/n_cells for the
        requested genes, ranked to the top N cell types by mean expression.
        """
        if self.policy.data_policy not in ("aggregate", "preview"):
            raise ToolError(
                "EXPRESSION_VALUES_DENIED",
                "Expression values require aggregate or preview data policy.",
                "Set data_policy=aggregate (or preview) in .cmg-mcp-policy.json.",
            )
        dataset = self.registry.get(handle)
        long = self.expression.lookup(
            dataset,
            genes,
            top_n_cell_types=top_n_cell_types,
            min_pct_expressing=min_pct_expressing,
            min_n_cells=min_n_cells,
        )
        limit = max(0, min(int(top_n), 100))
        out = self._base()
        out.update(
            {
                "handle": handle,
                "genes_requested": list(genes or []),
                "top_n_cell_types": top_n_cell_types,
                "n_rows": int(len(long)),
                "rows": json.loads(
                    long.head(limit)[
                        [c for c in long.columns if c != "dimmed"]
                    ].to_json(orient="records")
                )
                if not long.empty
                else [],
            }
        )
        self._audit("expression_lookup", handle, out)
        return out

    @_tool_error
    def query_rows(
        self,
        handle: str,
        columns: Optional[list[str]] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict:
        if self.policy.data_policy != "preview" or not self.policy.allow_row_preview:
            raise ToolError(
                "ROW_PREVIEW_DENIED",
                "Row preview is disabled by policy.",
                "Set allow_row_preview=true and data_policy=preview.",
            )
        dataset = self.registry.get(handle)
        limit = max(0, min(int(limit), self.policy.max_preview_rows))
        df = self.datasets.query(dataset, columns=columns, limit=limit, offset=offset)
        out = self._base()
        out.update(
            {
                "handle": handle,
                "rows": len(df),
                "columns": list(df.columns),
                "data": json.loads(df.to_json(orient="records")),
            }
        )
        self._audit("query_rows", handle, out)
        return out

    @_tool_error
    def plot(
        self,
        handle: str,
        plot_type: str,
        params: Optional[dict] = None,
        out_path: str = "figure.png",
        return_image: bool = True,
    ) -> dict:
        """Render a plot to a workspace file; by default also return a PNG preview.

        The preview lets the AI look at what it drew. It is sent under the same
        `allow_images` consent the artifact already needs; pass
        return_image=false to only write the file.
        """
        if not self.policy.allow_images:
            raise ToolError(
                "IMAGES_DENIED",
                "Image export is disabled by policy.",
                "Set allow_images=true in .cmg-mcp-policy.json.",
            )
        dataset = self.registry.get(handle)
        resolved = self.policy.resolve_path(out_path, write=True)
        path, preview = self.plots.render_with_preview(
            dataset, plot_type, resolved, params=params or {}
        )
        out = self._base()
        out.update(
            {
                "handle": handle,
                "plot_type": plot_type,
                "artifact": str(path.relative_to(self.policy.workspace_root)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
        if return_image:
            out["image_preview"] = {
                "mime_type": "image/png",
                "data": base64.b64encode(preview).decode("ascii"),
            }
        self._audit("plot", handle, out)
        return out

    @_tool_error
    def export_table(
        self, handle: str, out_path: str, format: Optional[str] = None
    ) -> dict:
        dataset = self.registry.get(handle)
        resolved = self.policy.resolve_path(out_path, write=True)
        path = self.datasets.export(dataset, resolved, fmt=format)
        out = self._base()
        out.update(
            {
                "handle": handle,
                "artifact": str(path.relative_to(self.policy.workspace_root)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
        self._audit("export_table", handle, out)
        return out

    @_tool_error
    def close_dataset(self, handle: str) -> dict:
        self.registry.close(handle)
        out = self._base()
        out.update({"handle": handle, "closed": True})
        self._audit("close_dataset", handle, out)
        return out

    @_tool_error
    def list_database(
        self,
        query: str = "",
        cell_type: str = "",
        organism: str = "",
        dataset_type: str = "",
        researcher: str = "",
        tags: Optional[list[str]] = None,
    ) -> dict:
        """List datasets already imported into the app's local database.

        Unlike every other tool, this is not scoped to the current
        workspace — it is the researcher's whole local catalog. Requires
        `allow_database=true`.
        """
        db = self._require_database()
        metas = db.list(
            query=query,
            cell_type=cell_type,
            organism=organism,
            dataset_type=dataset_type,
            researcher=researcher,
            tags=tags,
        )
        out = self._base()
        out["datasets"] = [self._redact_db_metadata(m) for m in metas]
        self._audit("list_database", response=out)
        return out

    @_tool_error
    def describe_database(self, dataset_id: str, include_schema: bool = True) -> dict:
        db = self._require_database()
        info = db.describe(dataset_id, include_schema=include_schema)
        out = self._base()
        out.update(self._redact_db_metadata(info))
        self._audit("describe_database", response=out)
        return out

    @_tool_error
    def load_from_database(self, dataset_id: str) -> dict:
        """Load a database entry into a handle, same as `load_dataset`.

        Unlike `load_dataset`, this follows the app's manifest-based import
        path, so companion data (pct_matrix/gene_index/cell_type_summary for
        Expression Summary datasets) comes attached when it was imported
        with a manifest.
        """
        db = self._require_database()
        dataset = db.load(dataset_id)
        handle = self.registry.add(dataset, f"database:{dataset_id}")
        out = self._describe(dataset, handle)
        self._audit("load_from_database", handle, out)
        return out

    @_tool_error
    def get_help(
        self, query: Optional[str] = None, section: Optional[str] = None
    ) -> dict:
        out = self._base()
        if section:
            out["section"] = section
            out["markdown"] = self.help.get(section)
        else:
            found = self.help.search(query) if query else self.help.sections()
            out["sections"] = [
                {k: v for k, v in item.items() if k != "path"} for item in found
            ]
        self._audit("get_help", response=out)
        return out


_WORKFLOWS = {
    "de-analysis": '# DE analysis\n\n1. `load_dataset(path, type_hint="differential_expression")`\n2. `filter_dataset(handle, mode="statistical", criteria={...})`\n3. `plot(handle, plot_type="volcano")`\n4. `summarize_dataset(handle)`\n',
    "expression-summary": '# Expression summary\n\n1. `load_dataset(path, type_hint="expression_summary")`\n2. `describe_dataset(handle)`\n3. `search_genes(handle, query="...")` to find a gene_id/gene_name (always allowed)\n4. `expression_lookup(handle, genes=[...], top_n_cell_types=10)` for numeric values (needs `aggregate`/`preview`)\n5. `plot(handle, plot_type="expression_dot")` for the image (needs `allow_images`+`allow_write`)\n',
    "composition": '# Composition\n\n1. `load_dataset(path, type_hint="composition")`\n2. `summarize_dataset(handle)`\n3. `plot(handle, plot_type="composition")`\n',
    "compare-datasets": "# Compare datasets\n\n1. `load_dataset` for each DE file\n2. `compare_datasets(handles=[...])` for overlap counts\n3. Add `include_genes=true` only with aggregate/preview policy\n4. The response has `result_handle` for the comparison table: `export_table(result_handle, ...)`\n",
    "enrichment": '# GO/KEGG enrichment\n\n1. `load_dataset(path, type_hint="differential_expression")`\n2. Ensure `allow_network=true` and `data_policy=aggregate`/`preview`\n3. Dataset source: `run_enrichment(handle, direction="TOTAL", libraries=[...])`\n4. Pasted gene list: `run_enrichment_paste(gene_list=[...], libraries=[...])`\n5. Meta-signature handle (has meta_fdr_fisher/meta_log2fc_mean/symbol columns): `run_enrichment_meta(handle, meta_cutoff=0.05, libraries=[...])`; add `prerank=true` for GSEA prerank instead of ORA\n6. Each run returns `result_handle`: `plot(result_handle, plot_type="go_dot")` or `export_table(result_handle, "go.xlsx")`\n',
    "meta-analysis": (
        "# Cross-dataset meta-analysis\n\n"
        "Combine different experiments (studies, models, cohorts, species). "
        "Comparisons against one shared control are one experiment: their "
        "combined p is underestimated, and the experiment's time-series / "
        "co-expression module result answers within-experiment questions.\n\n"
        "1. `load_dataset` / `load_from_database` for each DE (or GO/KEGG) result\n"
        "2. Genes: `meta_genes(handles=[...], cross_species=true if species differ)`; "
        "terms: `meta_terms(handles=[...])` (term_ids optional)\n"
        "3. Report `n_experiments`, `meta_counts` (`significant` = directional Stouffer "
        "FDR; concordant up/down vs discordant; random-effects count; "
        "`significant_fisher` = any direction), and every item in `caveats` and "
        "`notices` (especially Possible Shared Control, One Comparison per Experiment)\n"
        "4. Names need `include_genes`/`include_terms` + aggregate policy; rows need "
        "`include_table` + preview\n"
        "5. `plot(result_handle, plot_type=\"meta_volcano\")`, "
        "`export_table(result_handle, ...)`, or `run_enrichment_meta(result_handle)`\n"
        "6. Within-experiment results next to it: `link_results(handles=[meta "
        "result_handle, multi_group handle(s), DE handle(s)], where='meta.dir == "
        "\"down\" and meta.fdr < 0.05 and mod.module == \"3\"')`; then "
        "`run_enrichment_paste(gene_list=genes)` on the selection\n"
    ),
    "database": '# Local database\n\nRequires `allow_database=true` — this is NOT scoped to the current workspace; it lists every dataset imported into the app on this machine.\n\n1. `list_database(query="...", organism="...", tags=[...])` to search the catalog\n2. `describe_database(dataset_id)` for metadata + schema\n3. `load_from_database(dataset_id)` for a handle (brings Expression Summary companion data along, unlike `load_dataset`)\n',
}

TOOL_DESCRIPTIONS = {
    "list_datasets": "List datasets loaded in this MCP session.",
    "load_dataset": "Load a workspace file and return a dataset handle plus schema.",
    "describe_dataset": "Describe a handle: type, rows, columns, dtypes, metadata.",
    "summarize_dataset": "Return a JSON-safe summary for a handle.",
    "filter_dataset": "Apply a filter and return a new child handle (counts only).",
    "compare_datasets": "Compare >=2 DE handles; counts by default, gene lists opt-in. Returns result_handle for the comparison table.",
    "meta_genes": "Gene-level meta-analysis across >=2 DE handles (Fisher/Stouffer/random-effects, same as GUI Analysis > Meta-analysis). Counts by default; gene names need aggregate, table rows need preview. Handles sharing a recorded experiment_id count as one experiment (representatives picks which); a name-based guess of a shared control only warns. Significance = Stouffer FDR (directional). Options: random_effects DL|REML, ci wald|hksj|hksj_mod, weight_by_sample_size. Returns result_handle (plot meta_volcano, export_table, run_enrichment_meta).",
    "link_results": "Line up results on one gene axis (same as GUI Analysis > Link Results): meta_genes result_handle, Multi-Group (LRT / time-series padj, co-expression module) and DE handles. Columns label.field (meta.fdr = Stouffer FDR, meta.dir, meta.effect, meta.concordant, meta.k; within padj or pvalue/r2, module, found; de log2fc/padj/dir); where picks genes, e.g. 'meta.dir == \"down\" and meta.fdr < 0.05 and mod.module == \"3\"'. Genes match by gene_id when shared, else symbol; species are mapped to human orthologs when mixed. Counts by default; gene names need aggregate, rows need preview. Returns result_handle.",
    "meta_terms": "Term-level meta-analysis across >=2 GO/KEGG result handles (same as GUI Analysis > Meta-analysis, GO/KEGG terms). term_ids optional: defaults to terms with FDR <= term_fdr_max in any dataset. Counts by default; term names need aggregate, table rows need preview. Returns result_handle.",
    "run_enrichment": "Run GO/KEGG ORA on a DE handle; network + aggregate/preview policy. Returns result_handle (plot go_dot/go_bar, export_table).",
    "run_enrichment_paste": "Run GO/KEGG ORA on a pasted gene list; network + aggregate/preview policy. Returns result_handle.",
    "list_modules": "Module list of a Multi-Group handle (co-expression / clustering / time-series result): module, size, pattern (sample group where the module's mean z-score is highest/lowest), mean z per group. Sizes/patterns need aggregate; top genes need preview.",
    "run_enrichment_modules": "GO/KEGG ORA once per module of a Multi-Group handle (mode='modules', grey/0 left out unless listed) or on its padj-passing genes (mode='significant'); background = the dataset's genes (local GO engine, no KEGG) unless dataset_background=false. Each module's rows have module and gene_set='Module N'. Network + aggregate/preview policy. Returns result_handle.",
    "run_enrichment_meta": "Run GO/KEGG ORA or GSEA prerank on a meta-signature handle; network + aggregate/preview policy. Returns result_handle.",
    "search_genes": "Search gene_id/gene_name by substring on an expression_summary handle.",
    "expression_lookup": "Gene x cell-type expression values for an expression_summary handle; aggregate/preview policy.",
    "query_rows": "Preview rows; requires preview policy opt-in.",
    "plot": "Render a registered plot type to a workspace image and return a PNG preview you can look at (return_image=false to skip); requires image + write opt-in.",
    "export_table": "Export a handle to a workspace file; requires write opt-in.",
    "integrate_rna_atac": "Join a DE and an ATAC-seq DA handle by gene (same as GUI Analysis > Integrate RNA + ATAC): concordance counts and result_handle (plot quadrant, export_table). Also tests whether DEGs have DA peaks more often than chance: odds ratios (raw, and adjusted for peaks per gene), by TSS distance, and direction agreement. Counts and statistics only. Read notices: they say when the background or the direction looks wrong.",
    "tf_activity": "Which transcription factors may drive a change: TF activity (chromVAR, motif enrichment, footprint handles, or an ATAC-seq handle with a motif site table) next to the TF's own expression (same as GUI Analysis > TF Activity x Expression). Counts per call by default; TF names (include_tfs) need aggregate. Read notices: a chromVAR result of few samples is only ranked, not tested. Returns result_handle (plot tf_activity, export_table).",
    "close_dataset": "Release a dataset handle.",
    "list_database": "List the local database catalog (all projects on this machine); requires allow_database.",
    "describe_database": "Describe one local database entry by dataset_id; requires allow_database.",
    "load_from_database": "Load a local database entry into a handle (with companion data); requires allow_database.",
    "get_help": "Search/list F1 help sections or return one section as Markdown.",
}


def _with_image_content(out: dict):
    """Turn a tool dict carrying `image_preview` into text + image content blocks.

    The JSON text is everything except the base64 preview, so clients that
    only read text get the same payload as before.
    """
    from mcp_types import CallToolResult, ImageContent, TextContent

    out = dict(out)
    image = out.pop("image_preview", None)
    content = [
        TextContent(type="text", text=json.dumps(out, ensure_ascii=False, indent=2))
    ]
    if image:
        content.append(
            ImageContent(type="image", data=image["data"], mime_type=image["mime_type"])
        )
    return CallToolResult(content=content)


def _image_tool(fn: Callable):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return _with_image_content(fn(*args, **kwargs))

    return wrapper


_IMAGE_TOOLS = {"plot"}


def build_server(policy: Optional[MCPPolicy] = None, database_dir: Optional[str | Path] = None):
    """Build the MCP server. Requires the optional `mcp` package."""
    try:
        from mcp.server.mcpserver import MCPServer
    except Exception as exc:  # pragma: no cover - optional dependency
        raise RuntimeError(
            "The MCP SDK is not installed. Install with: "
            "pip install 'cmg-seqviewer[mcp]'"
        ) from exc
    from version import __version__

    service = MCPToolService(policy, database_dir=database_dir)
    server = MCPServer(
        name="cmg-seqviewer",
        title="CMG-SeqViewer",
        description="Headless dataset inspection, filtering, plotting, and help.",
        version=__version__,
    )
    for name, description in TOOL_DESCRIPTIONS.items():
        fn = getattr(service, name)
        if name in _IMAGE_TOOLS:
            server.add_tool(
                _image_tool(fn), name=name, description=description,
                structured_output=False,
            )
        else:
            server.add_tool(fn, name=name, description=description)

    @server.resource("help://index", mime_type="application/json")
    def help_index() -> str:
        sections = [
            {k: v for k, v in item.items() if k != "path"}
            for item in service.help.sections()
        ]
        return json.dumps(sections, ensure_ascii=False)

    @server.resource("help://section/{slug}", mime_type="text/markdown")
    def help_section(slug: str) -> str:
        return service.help.get(slug)

    @server.resource("schema://dataset/{dataset_type}", mime_type="application/json")
    def dataset_schema(dataset_type: str) -> str:
        try:
            dtype = DatasetType(dataset_type)
        except ValueError:
            return json.dumps(
                {
                    "error_code": "BAD_TYPE",
                    "message": f"Unknown dataset_type: {dataset_type}",
                }
            )
        return json.dumps(
            {
                "dataset_type": dtype.value,
                "required_columns": service.datasets.required_columns(dtype),
            },
            ensure_ascii=False,
        )

    @server.resource("docs://pipeline-integration", mime_type="text/markdown")
    def pipeline_integration_doc() -> str:
        path = (
            Path(__file__).resolve().parents[1]
            / "docs"
            / "developer"
            / "pipeline-integration.md"
        )
        if not path.exists():
            return (
                "# Pipeline integration\n\n"
                "The full specification is shipped in the source repository at "
                "`docs/developer/pipeline-integration.md`."
            )
        return path.read_text(encoding="utf-8")

    for workflow_name, workflow_text in _WORKFLOWS.items():

        def _make_workflow(text: str):
            def _workflow() -> str:
                return text

            return _workflow

        server.resource(
            f"workflow://{workflow_name}", name=workflow_name, mime_type="text/markdown"
        )(_make_workflow(workflow_text))

    @server.prompt(
        name="de-analysis", description="DE: load → filter → volcano → summary"
    )
    def de_analysis_prompt() -> str:
        return (
            "Use load_dataset, filter_dataset (mode=statistical), plot "
            "(plot_type=volcano), and summarize_dataset. Keep data_policy at "
            "schema_only unless the user explicitly opted in."
        )

    @server.prompt(
        name="expression-summary",
        description="Expression Summary: inspect schema → dot plot",
    )
    def expression_summary_prompt() -> str:
        return (
            "Use load_dataset with type_hint=expression_summary, describe_dataset, "
            "then plot with plot_type=expression_dot. Prefer aggregate/schema-only "
            "outputs; ask before enabling row preview or images."
        )

    @server.prompt(
        name="composition", description="Composition: inspect groups → composition plot"
    )
    def composition_prompt() -> str:
        return (
            "Use load_dataset with type_hint=composition, summarize_dataset for group "
            "counts, and plot with plot_type=composition. Report FDR/PropRatio "
            "interpretation without exposing raw rows by default. PropRatio is a "
            "ratio of mean proportions in propeller output (1 = no change) and a "
            "difference in some other tools (0 = no change); compare it with the "
            "PropMean.* columns before interpreting it."
        )

    @server.prompt(
        name="compare-datasets",
        description="Compare DE datasets: overlap counts, opt-in gene lists",
    )
    def compare_datasets_prompt() -> str:
        return (
            "Load each DE file, call compare_datasets with their handles, and report "
            "overlap counts. Ask before enabling include_genes or include_table; "
            "gene lists need aggregate/preview and tables need preview policy."
        )

    @server.prompt(
        name="meta-analysis",
        description="Cross-dataset meta-analysis across experiments (genes or GO terms)",
    )
    def meta_analysis_prompt() -> str:
        return (
            "Load each result, call meta_genes (DE) or meta_terms (GO/KEGG) with the "
            "handles, and report n_experiments, meta_counts (significant = directional "
            "Stouffer FDR), caveats and notices. If shared_control_warning is true, say "
            "the datasets look like one experiment, that combined p-values are "
            "underestimated, and suggest the experiment's time-series or module result "
            "instead. Treat significant_fisher as any-direction change only. To set the "
            "meta result next to within-experiment results, call link_results with the "
            "meta result_handle and the multi_group handles. Ask before enabling "
            "include_genes/include_terms or include_table."
        )

    @server.prompt(
        name="enrichment",
        description="GO/KEGG ORA: network + aggregate/preview policy",
    )
    def enrichment_prompt() -> str:
        return (
            "Load a DE dataset, confirm allow_network=true and aggregate/preview "
            "data policy, then call run_enrichment with direction and libraries. "
            "Do not enable include_table unless the policy is preview."
        )

    return server


def main() -> int:
    if os.environ.get("CMG_MCP_DISABLE") == "1":
        print("CMG-SeqViewer MCP is disabled by CMG_MCP_DISABLE=1")
        return 1
    workspace = Path(os.environ.get("CMG_MCP_WORKSPACE", Path.cwd()))
    policy = MCPPolicy.from_file(workspace, os.environ.get("CMG_MCP_POLICY"))
    if not policy.enabled:
        print("CMG-SeqViewer MCP is disabled by .cmg-mcp-policy.json")
        return 1
    database_dir = os.environ.get("CMG_MCP_DATABASE_DIR")
    server = build_server(policy, database_dir=database_dir)
    server.run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
