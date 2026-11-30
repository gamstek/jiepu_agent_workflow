"""Exact one-to-one cosine matching with explicit preprocessing and denominators."""
import math

from .inputs import peaks_from


def preprocess(peaks, precursor_mz, *, relative_cutoff=0.01, precursor_exclusion_da=0.01, max_peaks=500, max_input_peaks=2000):
    merged = peaks_from(peaks, max_count=max_input_peaks)
    # Cutoff relative to the base FRAGMENT; a dominant intact precursor must
    # not make all weak fragment evidence disappear.
    fragments = [p for p in merged if p[0] < precursor_mz - precursor_exclusion_da and p[1] > 0]
    base = max((p[1] for p in fragments), default=0)
    kept = [p for p in fragments if p[1] >= relative_cutoff * base]
    above_cutoff = len(kept)
    kept = sorted(sorted(kept, key=lambda p: (-p[1], p[0]))[:max_peaks])
    return kept, dict(input_peak_count=len(peaks), merged_peak_count=len(merged), fragment_peak_count=len(fragments),
                      filtered_peak_count=len(kept), relative_cutoff=relative_cutoff,
                      cutoff_basis="base_fragment_intensity", precursor_exclusion_da=precursor_exclusion_da,
                      max_peaks=max_peaks, peak_cap_applied=above_cutoff > max_peaks)


def cosine(query, reference, *, ppm, tolerance_da):
    """Intensity-linear cosine; Hungarian assignment, no mass shift, no greedy matching."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    if not query or not reference:
        return dict(score=0.0, matched_peak_count=0, query_intensity_coverage=0.0, matched_pairs=[],
                    unexplained_query_peak_indices=list(range(len(query))))
    qm = max(p[1] for p in query)
    rm = max(p[1] for p in reference)
    q = np.array([p[1] / qm for p in query])
    r = np.array([p[1] / rm for p in reference])
    weights = np.zeros((len(query), len(reference)))
    for i, (mz, _) in enumerate(query):
        for j, (ref_mz, _) in enumerate(reference):
            if abs(mz - ref_mz) <= max(tolerance_da, mz * ppm * 1e-6):
                weights[i, j] = q[i] * r[j]
    ii, jj = linear_sum_assignment(weights, maximize=True)
    pairs = [(int(i), int(j)) for i, j in zip(ii, jj) if weights[i, j] > 0]
    explained = {i for i, _ in pairs}
    dot = sum(weights[i, j] for i, j in pairs)
    score = float(dot / math.sqrt(float(q @ q) * float(r @ r)))
    return dict(score=max(0.0, min(1.0, score)), matched_peak_count=len(pairs),
                query_intensity_coverage=float(sum(q[i] for i in explained) / sum(q)),
                matched_pairs=[dict(query_index=i, reference_index=j, query_mz=query[i][0],
                                    reference_mz=reference[j][0], error_da=query[i][0] - reference[j][0]) for i, j in pairs],
                unexplained_query_peak_indices=[i for i in range(len(query)) if i not in explained])
