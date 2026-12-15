"""Pair-specific numerical constraints and ID-independent failed proposal history."""
import hashlib
import json

from ..spectrum.analysis_tools import CORE_TEMPLATES, CORE_SMILES


def core_element_excess(target_formula, core_formula):
    from ..spectrum.calculations import formula_counts
    if not target_formula or not core_formula:
        return {}
    try:
        target = formula_counts(target_formula); core = formula_counts(core_formula)
    except (ValueError,TypeError):
        return {}  # Malformed definitions still go through the existing validator.
    return {element: dict(core=count, target=target.get(element, 0)) for element, count in core.items()
            if count > target.get(element, 0)}


def registered_pair_constraints(formulas):
    rows = []
    for formula in formulas:
        blocked = []
        for subtype, (_, core) in CORE_TEMPLATES.items():
            excess = core_element_excess(formula["formula"], core)
            if excess:
                blocked.append(dict(subtype=subtype, core_formula=core, element_excess=excess))
        if blocked:
            rows.append(dict(formula_candidate_id=formula["candidate_id"], target_formula=formula["formula"],
                             incompatible_pairs=blocked))
    return dict(rows=rows, scope="只阻断明确元素数不足的分子式/已登记母核组合；不排除该分子式的其他母核，不将模板未覆盖当反证。换candidate_id不改变元素约束")


def scaffold_fingerprint(proposal, target_formula):
    subtype = proposal["subtype"]
    core = proposal.get("core_formula") or (CORE_TEMPLATES.get(subtype) or (None, None))[1]
    smiles = proposal.get("core_smiles") or CORE_SMILES.get(subtype)
    # A registered selection already has a unique fixed topology. IDs, wording
    # and confidence never change the composition/definition being checked.
    content = dict(formula_candidate_id=proposal["formula_candidate_id"], target_formula=target_formula,
                   family_id=proposal["family_id"], subtype=subtype, core_formula=core, core_smiles=smiles)
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def scaffold_failure_history(records, review_round):
    return {item["fingerprint"]: item for record in records if record.get("stage") == "S3"
            for item in record.get("scaffold_proposal_failures", ()) if item["formula_review_round"] == review_round}
