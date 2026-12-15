"""Input-only warnings; never infer a replacement precursor or consult labels."""


def input_consistency(precursor_mz,adduct,peaks,formula_checks,fragment_support):
    if precursor_mz is None or not peaks:
        return dict(status="not_run",warnings=[],scope="未提供谱图输入，未检查质量字段一致性")
    precursor=float(precursor_mz)
    strong=[p for p in peaks if float(p["relative_intensity_pct"])>3]
    above=sorted((p for p in strong if float(p["mz"])>precursor+.01),key=lambda p:-float(p["relative_intensity_pct"]))
    warnings=[]
    if above:
        warnings.append(dict(code="strong_peaks_above_precursor",peak_ids=[p["peak_id"] for p in above[:5]],count=len(above),
            reason=f"有{len(above)}个强峰m/z高于声明前体超过0.01 Da；需核对前体m/z是否误填中性质量、加合物标注、同位素或共隔离来源",
            action="核对原始前体记录及质量字段含义；不能由这些峰自动改写前体或加合物"))
    below=[p for p in strong if float(p["mz"])<precursor-.01]
    eligible={r["candidate_id"] for r in formula_checks if r["eligible"]}
    supported={pid for row in fragment_support if row["formula_candidate_id"] in eligible for pid in row["strong_matched_peak_ids"]}
    if below and fragment_support:
        strongest=max(below,key=lambda p:float(p["relative_intensity_pct"]))
        if strongest["peak_id"] not in supported:
            warnings.append(dict(code="strongest_fragment_unsupported",peak_ids=[strongest["peak_id"]],
                reason="声明前体以下最强碎片在程序合格分子式中没有碎片式质量匹配；当前候选支持不足",
                action="核对前体m/z、加合物、容差/元素范围及谱图纯度；不编造母核或用历史答案补足"))
    return dict(status="needs_review" if warnings else "no_obvious_conflict",warnings=warnings,
        declared_precursor_mz=str(precursor_mz),declared_adduct=adduct,automatic_correction=False,
        scope="输入及已有候选支持的启发式提示；不证明质量字段错误，不确认前体/加合物，不改变候选合格条件")
