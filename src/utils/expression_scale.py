"""Is an expression matrix already on a log scale (VST, rlog, log2 CPM)?"""
import numpy as np


def looks_log_scaled(values) -> bool:
    """Counts are non-negative and reach the hundreds; log-scale values rarely pass 30."""
    values = np.asarray(values, dtype=float)
    finite = values[np.isfinite(values)]
    return bool(finite.size > 0 and (finite.min() < 0 or np.percentile(finite, 99) < 30))
