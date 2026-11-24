"""Explicit mass conventions; never overwrite input or infer an adduct from peaks."""
from decimal import Decimal


def mass_hypotheses(spectrum, shifts):
    raw = Decimal(str(spectrum.precursor_mz))
    shift = Decimal(str(shifts[spectrum.declared_adduct]))
    conventions = ("ion_mz", "neutral_mass") if spectrum.mass_convention == "unknown" else (spectrum.mass_convention,)
    result = []
    for convention in conventions:
        mz, neutral = (raw, raw-shift) if convention == "ion_mz" else (raw+shift, raw)
        if mz <= 0 or neutral <= 0:
            continue
        result.append(dict(hypothesis_id=f"h{len(result)+1}", mz=mz, neutral_mass=neutral,
            adduct=spectrum.declared_adduct, mass_convention=convention,
            source="computed" if spectrum.mass_convention == "unknown" or convention == "neutral_mass" else spectrum.precursor_source if spectrum.precursor_source != "unknown" else "computed",
            confirmed=False, reason=(
                f"{spectrum.mass_field}含义未明确，比较离子m/z和中性质量解释；保持原始字段与加合物不变"
                if spectrum.mass_convention == "unknown" else
                "按明确的质量约定换算；不表示实测前体或加合物已独立确证")))
    if not result:
        raise ValueError("质量与加合物无法产生正的前体m/z及中性质量")
    return result


def formula_precursor(card, formula_id):
    formula = next(f for f in card.formula_candidates if f.candidate_id == formula_id)
    return next(h for h in card.precursor_hypotheses if h.hypothesis_id == formula.precursor_hypothesis_id)


def hypothesis_context(card, active_formula_ids=()):
    active = set(active_formula_ids)
    return dict(raw_mass=str(card.spectrum.precursor_mz), raw_mass_field=card.spectrum.mass_field,
        declared_mass_convention=card.spectrum.mass_convention,
        automatic_input_correction=False,
        hypotheses=[dict(**h.model_dump(mode="json"), formula_candidate_ids=[f.candidate_id for f in card.formula_candidates
            if f.precursor_hypothesis_id == h.hypothesis_id and (not active or f.candidate_id in active)])
            for h in card.precursor_hypotheses],
        interpretation="按候选绑定的前体假设核对质量、丢失与检索；模型可比较/选择，不能改写原始输入或混用分支；假设仍未实测确证")
