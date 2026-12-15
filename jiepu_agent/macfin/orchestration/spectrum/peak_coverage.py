"""Recorded peak explanation coverage, independent of structure validity."""


def peak_coverage(audit):
    data = audit.model_dump(mode="json") if hasattr(audit, "model_dump") else audit or {}
    rows = [r for r in data.get("rows", ()) if r.get("status") != "precursor"]
    strong = [r for r in rows if r.get("is_strong")]
    all_explained = [r for r in rows if r.get("status") in ("proposed", "composition_supported")
        and float(r.get("relative_intensity_pct",0))>0
        and r.get("assignment") and (r.get("evidence_layers") or {}).get("ion_formula") == "pass"
        and not any(c.get("status") == "fail" for c in r.get("checks", ()))]
    explained = [r for r in all_explained if r.get("is_strong")]
    weak = [r for r in all_explained if not r.get("is_strong")]
    # A file citation plus an ion mass alone does not establish a combination.
    justified = [r for r in all_explained if any((r.get("evidence_layers") or {}).get(k)=="pass"
                 for k in ("element_difference", "rule_applicability"))]
    justified_ids = list(dict.fromkeys(r["peak_id"] for r in justified))
    profile = data.get("spectrum_profile") or {}
    weak_combination = bool(profile.get("weak_fragmentation") and len(justified_ids)>=2
        and any(not r.get("is_strong") for r in justified))
    explained_ids = {r["peak_id"] for r in explained}
    missing = list(dict.fromkeys([*data.get("unexplained_strong_peak_ids", ()),
        *(r["peak_id"] for r in strong if r["peak_id"] not in explained_ids)]))
    intensity = sum(float(r["relative_intensity_pct"]) for r in strong)
    return dict(status="unavailable" if not data else "partial" if missing else "complete",
        strong_peak_count=len(strong), explained_strong_peak_count=len(explained),
        explained_strong_peak_ids=[r["peak_id"] for r in explained], unexplained_strong_peak_ids=missing,
        count_coverage_pct=round(100*len(explained)/len(strong), 2) if strong else None,
        intensity_coverage_pct=round(100*sum(float(r["relative_intensity_pct"]) for r in explained)/intensity, 2) if intensity else None,
        annotation_error_count=len(data.get("annotation_errors", ())), evidence_refs=list(data.get("evidence_refs", ())),
        explained_weak_peak_count=len(weak), explained_weak_peak_ids=[r["peak_id"] for r in weak],
        strict_match_peak_ids=[r["peak_id"] for r in all_explained if r.get("mass_match_tier")=="strict"],
        expanded_match_peak_ids=[r["peak_id"] for r in all_explained if r.get("mass_match_tier")=="expanded"],
        spectrum_profile=profile, missing_peak_applicability=data.get("missing_peak_applicability") or {},
        weak_combination_support=dict(eligible=weak_combination, verified_peak_ids=justified_ids,
            requirement="弱碎裂代理成立，至少2个不同峰通过离子式及组成差量/明确规则条款核对，其中至少1个弱峰；仍不确认独立机理或唯一结构"),
        interpretation="覆盖率描述已有离子式及规则/组成关系假设，不是结构正确率；未解释峰、机制与位点歧义仍保留")
