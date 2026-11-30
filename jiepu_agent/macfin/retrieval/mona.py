"""MoNA REST retrieval and local exact cosine scoring.

MoNA filter syntax and its string-valued mass-window caveat were checked
against Google's mass-spectrometry 1.0.0 source package. See SOURCES.md.
"""
import math
from urllib.parse import quote

from .inputs import adduct_name, peaks_from
from .matching import cosine, preprocess

BASE = "https://mona.fiehnlab.ucdavis.edu"
ALGORITHM = "cosine_hungarian_intensity_linear_ppm_or_da_v1"


def metadata(entries):
    return {str(e.get("name", "")).strip().lower(): e.get("value")
            for e in entries if isinstance(e, dict)} if isinstance(entries, list) else {}


def number(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def window_queries(mz, ppm):
    """Split string ranges at digit boundaries; post-filter masses numerically."""
    half = mz * ppm * 1e-6
    lo, hi = mz - half, mz + half
    if lo <= 0:
        raise ValueError("Precursor mass window must be positive")
    boundaries = []
    b = 10
    while b <= hi:
        if lo < b <= hi:
            boundaries.append(b)
        b *= 10
    segments = list(zip([lo, *boundaries], [*(b - 1e-6 for b in boundaries), hi]))
    queries = [f"exists(metaData.name:'precursor m/z' and metaData.value>{start:.6f} and metaData.value<{end:.6f})"
               for start, end in segments if end > start]
    # Recover common exact boundary spellings excluded by strict string ranges.
    queries.extend(f"exists(metaData.name:'precursor m/z' and metaData.value:'{b}{suffix}')"
                   for b in boundaries for suffix in ("", ".0", ".000000"))
    return queries, bool(boundaries)


def normalize(record):
    meta = metadata(record.get("metaData"))
    compounds = record.get("compound") or []
    if isinstance(compounds, dict):
        compounds = [compounds]
    compound = compounds[0] if compounds else {}
    cm = metadata(compound.get("metaData"))
    raw_adduct = meta.get("precursor type")
    try:
        adduct = adduct_name(raw_adduct)
    except ValueError:
        adduct = None
    mode = str(meta.get("ionization mode") or "").lower()
    mode = "positive" if mode in ("positive", "pos", "+") else "negative" if mode in ("negative", "neg", "-") else None
    implied_mode = ("positive" if adduct.endswith("+") else "negative") if adduct else None
    polarity_conflict = bool(mode and implied_mode and mode != implied_mode)
    names = [str(n.get("name")) for n in compound.get("names", []) if isinstance(n, dict) and n.get("name")]
    tags = [str(t.get("text", "")).lower() for t in record.get("tags", []) if isinstance(t, dict)]
    predicted = any("in-silico" in t or "in silico" in t for t in tags)
    peaks = []
    for token in str(record.get("spectrum", "")).split():
        pair = token.split(":")
        if len(pair) != 2:
            raise ValueError("Malformed MoNA m/z:intensity spectrum")
        peaks.append(pair)
    record_id = str(record.get("id") or "")
    return dict(record_id=record_id, source="mona", source_url=f"{BASE}/spectra/display/{quote(record_id, safe='')}",
                name=names[0] if names else "", smiles=cm.get("smiles") or None,
                inchi=compound.get("inchi") or cm.get("inchi") or None,
                inchikey=compound.get("inchiKey") or cm.get("inchikey") or None,
                formula=cm.get("molecular formula"), precursor_mz=number(meta.get("precursor m/z")),
                adduct=adduct, reported_adduct=raw_adduct, polarity=mode or implied_mode,
                polarity_conflict=polarity_conflict, ms_level=meta.get("ms level"),
                instrument=meta.get("instrument type") or meta.get("instrument"),
                collision_energy=meta.get("collision energy"), in_silico=predicted, is_mixture=len(compounds) > 1,
                record_license=record.get("license") or meta.get("license"), peaks=peaks_from(peaks, max_count=100000))


def search(query, cfg, http):
    queries, boundary = window_queries(query["precursor_mz"], cfg["precursor_ppm"])
    seen, hits, issues = set(), [], []
    counts = dict(pages=0, retrieved_records=0, in_window_records=0, scored_records=0, rejected_records=0)
    incomplete, stopped = boundary, False
    if boundary:
        issues.append("Mass window crosses a digit boundary; exact integer spellings may be incompletely indexed by MoNA")
    try:
        for expression in queries:
            if stopped:
                break
            page = 0
            while True:
                if counts["pages"] >= cfg["max_pages"]:
                    incomplete, stopped = True, True
                    issues.append("MoNA page budget reached")
                    break
                data = http.request("GET", BASE + "/rest/spectra/search",
                                    params=dict(query=expression, size=100, page=page))
                if not isinstance(data, list):
                    raise ValueError("MoNA search response is not a spectrum list")
                counts["pages"] += 1
                counts["retrieved_records"] += len(data)
                for record in data:
                    if not isinstance(record, dict):
                        incomplete = True
                        counts["rejected_records"] += 1
                        continue
                    sid = str(record.get("id") or "")
                    if not sid:
                        incomplete = True
                        counts["rejected_records"] += 1
                        continue
                    if sid in seen:
                        incomplete = True
                        continue
                    seen.add(sid)
                    try:
                        hit = normalize(record)
                        precursor = hit["precursor_mz"]
                        if precursor is None or precursor <= 0:
                            raise ValueError("Missing valid reference precursor m/z")
                        delta = query["precursor_mz"] - precursor
                        # Small allowance only for six-decimal server query bounds.
                        if abs(delta) > query["precursor_mz"] * cfg["precursor_ppm"] * 1e-6 + 1e-6:
                            continue
                        if hit["ms_level"] is not None and str(hit["ms_level"]).lower() not in ("2", "ms2", "ms/ms"):
                            continue
                        if hit["adduct"] and hit["adduct"] != query["adduct"]:
                            continue
                        if hit["polarity"] and hit["polarity"] != query["polarity"]:
                            continue
                        if counts["in_window_records"] >= cfg["max_records"]:
                            incomplete, stopped = True, True
                            issues.append("MoNA spectrum budget reached before similarity ranking")
                            break
                        counts["in_window_records"] += 1
                        ref, prep = preprocess(hit.pop("peaks"), precursor,
                                               relative_cutoff=cfg["relative_cutoff"],
                                               precursor_exclusion_da=cfg["precursor_exclusion_da"], max_peaks=cfg["max_peaks"], max_input_peaks=100000)
                        hit.update(cosine(query["peaks"], ref, ppm=cfg["fragment_ppm"], tolerance_da=cfg["fragment_da"]))
                        counts["scored_records"] += 1
                        if hit["score"] < cfg["min_cosine"] or hit["matched_peak_count"] < cfg["min_matches"]:
                            continue
                        reasons = []
                        if not hit["adduct"]:
                            reasons.append("reference_adduct_unknown")
                        if not hit["polarity"] or hit["polarity_conflict"]:
                            reasons.append("reference_polarity_unknown_or_conflicting")
                        if hit["in_silico"]:
                            reasons.append("predicted_reference")
                        if hit["is_mixture"]:
                            reasons.append("mixture_reference")
                        hit.update(precursor_error_ppm=delta / precursor * 1e6, algorithm=ALGORITHM,
                                   reference_peaks=ref, reference_preprocessing=prep,
                                   direct_match_eligible=not reasons, limitations=reasons,
                                   query_intensity_coverage_basis="preprocessed_fragment_peaks")
                        hits.append(hit)
                    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
                        counts["rejected_records"] += 1
                        incomplete = True
                        if len(issues) < 20:
                            issues.append(f"{sid}: {type(exc).__name__}: {exc}")
                if stopped or len(data) < 100:
                    break
                page += 1
    except Exception as exc:
        incomplete = True
        issues.append(f"{type(exc).__name__}: {exc}")
        status = "partial" if counts["pages"] else "error"
    else:
        status = "partial" if incomplete else "completed"
    hits.sort(key=lambda h: (-h["score"], -h["matched_peak_count"], abs(h["precursor_error_ppm"]), h["record_id"]))
    return dict(source="mona", status=status, incomplete=incomplete, algorithm=ALGORITHM,
                hits=hits, statistics=counts, issues=issues,
                data_transmitted="precursor m/z window only; fragment peaks scored locally")
