"""GO term clustering: Jaccard similarity is right for large terms too.

The overlap counts used to come from an int8 matrix product, which wrapped
around at 128 shared genes: terms sharing that many genes got a tiny or
negative similarity and never clustered (they showed up as singletons).
"""

import itertools

import pandas as pd

from utils.go_clustering import GOClustering


def _genes(prefix, n):
    return {f"{prefix}{i}" for i in range(n)}


def _terms(gene_sets):
    return pd.DataFrame({
        "term_id": [f"GO:{i:07d}" for i in range(len(gene_sets))],
        "description": [f"term {i}" for i in range(len(gene_sets))],
        "fdr": [10.0 ** -(i + 2) for i in range(len(gene_sets))],
        "_gene_set": gene_sets,
    })


def test_similarity_matches_set_arithmetic_for_large_overlaps():
    shared = _genes("S", 300)
    sets = [shared | _genes("A", 10), shared | _genes("B", 25), _genes("S", 127),
            _genes("S", 128) | _genes("C", 5), _genes("D", 40)]
    matrix = GOClustering()._calculate_jaccard_similarity_matrix(sets)
    for i, j in itertools.combinations(range(len(sets)), 2):
        expected = len(sets[i] & sets[j]) / len(sets[i] | sets[j])
        assert abs(matrix[i, j] - expected) < 1e-12, (i, j, matrix[i, j], expected)


def test_large_overlapping_terms_cluster_together():
    immune = _genes("I", 180)
    cycle = _genes("C", 160)
    gene_sets = [immune | {"x1"}, immune | {"x2", "x3"}, immune,
                 cycle | {"y1"}, cycle, _genes("Z", 30)]
    clustered, clusters = GOClustering(0.7).cluster_terms(_terms(gene_sets))
    ids = clustered["cluster_id"].tolist()
    assert ids[0] == ids[1] == ids[2] != -1
    assert ids[3] == ids[4] != -1 and ids[3] != ids[0]
    assert ids[5] == -1                      # the unrelated term stays a singleton
    assert sorted(len(m) for m in clusters.values()) == [2, 3]
