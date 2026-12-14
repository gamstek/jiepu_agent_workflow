"""Mass windows and observational limits; these never identify a compound."""
import math

PRECURSOR_PPM = 5.0
FRAGMENT_STRICT_PPM = 5.0
FRAGMENT_SEARCH_PPM = 20.0
CHANNEL_PPM = 15.0
CHANNEL_FLOOR_MDA = 5.0  # Preserve the original matcher's explicit absolute floor.


def fragment_mass_tier(fragment):
    """Old records without a recorded search window retain the old 5 ppm limit."""
    if not fragment:
        return "unverified"
    try:
        ppm = float(fragment["ppm_abs"])
        tolerance = min(float(fragment.get("search_tolerance_ppm", FRAGMENT_STRICT_PPM)), FRAGMENT_SEARCH_PPM)
        if not all(math.isfinite(v) for v in (ppm, tolerance)) or not 0 <= ppm <= tolerance:
            return "unverified"
        return "strict" if ppm <= FRAGMENT_STRICT_PPM else "expanded"
    except (KeyError, TypeError, ValueError):
        return "unverified"


def spectrum_profile(peaks, precursor_mz, strong_threshold_pct=3.0):
    """A reproducible low-fragmentation proxy, not S/N or measured energy."""
    precursor = float(precursor_mz)
    intensity = lambda p: float(p.get("relative_intensity_pct", p.get("intensity", 0)))
    products = [p for p in peaks if float(p["mz"]) < precursor - .01 and intensity(p)>0]
    nearby = [p for p in peaks if abs(float(p["mz"]) - precursor) <= .005]
    parent_max = max((intensity(p) for p in nearby), default=0)
    product_max = max((intensity(p) for p in products), default=0)
    weak = bool(len(products) >= 2 and parent_max >= 90 and product_max <= 5)
    return dict(classification="precursor_dominated_weak_fragmentation" if weak else "not_established",
        weak_fragmentation=weak, product_peak_count=len(products),
        strong_product_count=sum(intensity(p) > strong_threshold_pct for p in products),
        max_product_relative_intensity_pct=product_max, precursor_nearby_max_relative_intensity_pct=parent_max,
        precursor_nearby_peak_ids=[p["peak_id"] for p in nearby if "peak_id" in p],
        criteria="条件前体±0.005Da内峰强度≥90%，至少2个低于条件前体0.01Da的峰，最强碎片≤5%；非仪器质量或噪声测量",
        missing_peak_policy="未在输入峰表观察到不等于实测缺失；检出限、实验可比性和规则适用性未核实，不作硬否决",
        calibration_status="not_calibrated", scope="绑定当前质量假设；前体附近峰不因此确证为母离子，不能据此宣称质量漂移已校正")


def channel_evidence(calc, table, peaks, adduct, *, ppm_tol=CHANNEL_PPM, capture_source=False):
    """Reuse original channels/windows, add weak hits without their intensity gate.

    The legacy matcher requires >=3% and a fraction of table intensity. That
    criterion remains recorded but is not an observation/detection threshold.
    Source capture keeps each matching reference and every missing row before
    presentation limits. It applies the same mass and intensity matching rules.
    """
    if not table or adduct not in ("[M+H]+", "[M-H]-"):
        missing = dict(status="unavailable", rows=[], hard_veto_allowed=False)
        if capture_source:
            missing.update(reference_table=table,
                           availability_reason="no_reference_table" if not table else "unsupported_adduct")
        return [], [], missing
    reference_table = calc._SCORING_TABLES.get(table, {})
    if capture_source and not reference_table.get("channels"):
        return [], [], dict(status="unavailable", rows=[], hard_veto_allowed=False,
                           reference_table=table, availability_reason="reference_table_not_loaded")
    values = [(float(p["mz"]), float(p.get("relative_intensity_pct", p.get("intensity", 0)))) for p in peaks]
    if capture_source:
        _, contrasts = calc._match_scoring_channels(table, values, adduct, ppm_tol, retain_raw_contrasts=True)
        for contrast in contrasts:
            peak = peaks[contrast.pop("peak_index")]
            contrast.update(peak_id=peak.get("peak_id"), tolerance_ppm=ppm_tol,
                            tolerance_floor_mda=CHANNEL_FLOOR_MDA,
                            scope="跨类通道仅作软参考；通道适用性及实验条件未核实")
    else:
        _, contrasts = calc._match_scoring_channels(table, values, adduct, ppm_tol)
    hits, missing = [], []
    want = "-" if adduct.endswith("-") else "+"
    for channel, entries in reference_table.get("channels", {}).items():
        if calc._channel_polarity(channel) != want or calc._MOTHER_CHANNEL_RE.match(channel):
            continue
        for compound, reference in entries.items():
            mz = float(reference["mz"])
            tolerance_mda = max(CHANNEL_FLOOR_MDA, ppm_tol * mz / 1000)
            matches = [(abs(observed-mz), i) for i, (observed, strength) in enumerate(values)
                       if abs(observed-mz)*1000 <= tolerance_mda and strength > 0]
            if not matches:
                missing.append(dict(channel=channel, compound=compound, table_mz=mz,
                    status="not_observed_in_input", applicability="unverified", hard_veto_allowed=False,
                    reason="参考化合物通道未见于输入峰表；不能默认适用于当前修饰结构或假定检出限/碰撞能可比"))
                continue
            _, index = min(matches)
            observed, strength = values[index]
            plausible = calc._intensity_plausible(strength, reference["intensity"])
            error = abs(observed-mz)*1000
            hits.append(dict(channel=channel, compound=compound, table_mz=mz, table_int=reference["intensity"],
                obs_mz=observed, obs_int=strength, peak_id=peaks[index].get("peak_id"),
                error_mda=error, ppm_abs=abs(observed-mz)/mz*1e6,
                tolerance_ppm=ppm_tol, tolerance_floor_mda=CHANNEL_FLOOR_MDA, applied_tolerance_mda=tolerance_mda,
                legacy_intensity_plausible=plausible,
                evidence_tier="reference" if plausible else "weak_reference",
                scope="通道表软参考；质量窗含5mDa下限，不等同于碎片离子式通过20ppm核算；不确认具体结构"))
    hits.sort(key=lambda r: (-r["obs_int"], r["error_mda"], r["channel"], r["compound"]))
    rows = missing if capture_source else missing[:8]
    applicability = dict(status="recorded", total_missing_reference_entries=len(missing), rows=rows,
        omitted_count=len(missing)-len(rows), hard_veto_allowed=False,
        required_conditions=["规则确实适用于当前整体结构、极性和碎裂路径", "仪器/碰撞能可比", "输入峰表完整度和检出限已知"],
        scope="逐参考条目记录，截断不等于排除；未核实适用条件的缺峰仅列证据缺口")
    if capture_source:
        applicability.update(reference_table=table, reference_table_label=reference_table.get("table"),
                             tolerance_ppm=ppm_tol, tolerance_floor_mda=CHANNEL_FLOOR_MDA,
                             observation_matching="nearest_positive_peak_per_reference",
                             contrast_matching="first_plausible_unclaimed_peak_per_reference")
    return hits, contrasts, applicability


def representative_channel_hits(hits, limit):
    """Show distinct observed peaks before duplicate reference-compound rows."""
    primary, alternatives, seen = [], [], set()
    for hit in hits:
        key = hit["obs_mz"]
        if key in seen:
            alternatives.append(hit)
        else:
            primary.append(hit)
            seen.add(key)
    return (primary + alternatives)[:limit]
