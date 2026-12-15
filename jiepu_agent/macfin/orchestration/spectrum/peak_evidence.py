"""Numerical precursor/fragment relations, independent of mechanism claims."""
import math


def composition_relation_check(assignment, fragment, loss, fragments, observations, peaks, formula_id,
                               *,precursor_mz=None,adduct=None,formulas=(),precursor_hypotheses=()):
    from .calculations import formula_counts, format_formula, calc
    from .spectrum_evidence import fragment_mass_tier
    reason="缺少当前母式下可复核的元素差量"
    if not fragment or not loss:
        return False, reason
    observation=observations.get(loss.get("observation_id"))
    if not observation:return False, "组成关系缺少有效的质量差观测"
    try:
        if (loss["formula_candidate_id"]!=formula_id or fragment["formula_candidate_id"]!=formula_id
                or loss["to_fragment_id"]!=fragment["candidate_id"] or observation["to_peak_id"]!=fragment["peak_id"]
                or assignment.get("loss_observation_id") not in (None,observation["observation_id"])
                or fragment_mass_tier(fragment)=="unverified" or abs(fragment.get("charge",0))!=1):
            return False, "目标碎片、母式、电荷、质量差观测或目标ppm不一致"
        if loss.get("from_fragment_id") is None:
            if observation["from_peak_id"] is not None:
                return False, "前体组成候选不能绑定碎片起点的质量差观测"
            if adduct not in ("[M+H]+","[M-H]-"):
                return False, "当前前体组成关系仅支持声明的[M+H]+/[M-H]-，其他加合物保持未验证"
            formula=next((f for f in formulas if f["candidate_id"]==formula_id),None)
            if not formula:return False, "缺少当前母分子式，不能反推前体组成补足证据"
            hypothesis=next((h for h in precursor_hypotheses if h["hypothesis_id"]==formula["precursor_hypothesis_id"]),None)
            if (not hypothesis or hypothesis["adduct"]!=adduct or
                    observation["precursor_hypothesis_id"]!=hypothesis["hypothesis_id"]):
                return False, "前体假设、加合物、当前母式与质量差观测未正确绑定"
            origin_mz=float(precursor_mz)
            hypothesis_mz=float(hypothesis["mz"])
            if not all(math.isfinite(v) for v in (origin_mz,hypothesis_mz)) or abs(hypothesis_mz-origin_mz)>1e-6:
                return False, "前体假设m/z与当前候选绑定的计算前体不一致"
            a=formula_counts(formula["formula"])
            theoretical=float(calc._cf.calc_exact_mass(a))+{**calc.ADDUCTS_POS,**calc.ADDUCTS_NEG}[adduct]
            charge=1 if adduct=="[M+H]+" else -1
            if not math.isfinite(theoretical) or theoretical<=0 or abs(origin_mz-theoretical)/theoretical*1e6>5 or fragment["charge"]!=charge:
                return False, "母分子式前体ppm超标或声明加合物与碎片电荷不一致"
            a["H"]=a.get("H",0)+charge
            if a["H"]<0:return False, "按声明加合物推导的前体离子式含负元素数"
            source_label="条件前体假设"+hypothesis["hypothesis_id"]
        else:
            source=fragments.get(loss["from_fragment_id"])
            if not source:return False, "组成关系缺少已计算的来源碎片，不能只填写离子式"
            if (source["formula_candidate_id"]!=formula_id or source.get("charge")!=fragment["charge"]
                    or fragment_mass_tier(source)=="unverified" or observation["from_peak_id"]!=source["peak_id"]):
                return False, "来源碎片、母式、电荷、质量差观测或来源ppm不一致"
            a=formula_counts(source["ion_formula"])
            origin_mz=float(peaks[source["peak_id"]]["mz"])
            source_label=source["peak_id"]
        b=formula_counts(fragment["ion_formula"])
        delta={e:a.get(e,0)-b.get(e,0) for e in set(a)|set(b)}
        expected={e:n for e,n in delta.items() if n}
        if any(n<0 for n in delta.values()) or not expected or expected!=formula_counts(loss["loss_formula"]):
            return False, "来源离子式减目标离子式与所引丢失组成不一致"
        mass=float(calc._cf.calc_exact_mass(expected))
        observed=float(observation["delta_da"])
        actual=origin_mz-float(peaks[fragment["peak_id"]]["mz"])
        tolerance=float(observation["tolerance_mda"])/1000
        if not all(math.isfinite(v) for v in (mass,observed,actual,tolerance)) or tolerance<=0 or max(abs(actual-observed),abs(observed-mass),abs(actual-mass))>tolerance:
            return False, "实测峰差、观测差量与理论组成质量不一致"
    except (KeyError,TypeError,ValueError):
        return False, "组成关系缺少可复核的公式或数值"
    return True, f"{source_label}（{format_formula(a)}，电荷{fragment['charge']}） → {fragment['peak_id']}，差量{loss['loss_formula']}的元素及精确质量吻合；前体加合物未因此独立确证，机制、环来源和位置未确认"
