"""Actionable S5 repairs and run-local rejection of unchanged failed structures."""
import re


def syntax_hints(smiles):
    """Locate simple syntax defects; these hints never repair a molecule."""
    rings, branches, bracket, hints = {}, [], False, []
    i=0
    while i<len(smiles):
        ch=smiles[i]
        if ch=="[":bracket=True
        elif ch=="]":bracket=False
        elif not bracket:
            if ch=="(":branches.append(i)
            elif ch==")":
                if branches:branches.pop()
                else:hints.append(dict(kind="unmatched_branch",reason=f"字符位置{i}的右括号没有对应左括号",action="修复支链括号配对"))
            elif ch.isdigit() or ch=="%":
                token=re.match(r"%\(\d+\)|%\d{2}|\d",smiles[i:])
                if token:
                    label=token[0]
                    if label in rings:rings.pop(label)
                    else:rings[label]=i
                    i+=len(label)-1
        i+=1
    for label,pos in rings.items():
        hints.append(dict(kind="unclosed_ring",ring_label=label,character_position=pos,
            reason=f"环号{label}在字符位置{pos}开启但未配对闭合",action="依据合法母核修复环连接和闭环编号，不直接在末尾盲补数字"))
    if branches:hints.append(dict(kind="unclosed_branch",character_positions=branches,reason="存在未闭合的支链括号",action="修复支链括号配对"))
    if bracket:hints.append(dict(kind="unclosed_atom_bracket",reason="原子方括号未闭合",action="修复原子方括号"))
    return hints


def parse_diagnostics(smiles):
    """Called only after normal RDKit parsing failed; no global log redirection."""
    from rdkit import Chem
    hints=syntax_hints(smiles)
    try:
        raw=Chem.MolFromSmiles(smiles,sanitize=False)
        if raw is not None:
            for problem in Chem.DetectChemistryProblems(raw):
                kind=problem.GetType()
                atoms=([problem.GetAtomIdx()] if hasattr(problem,"GetAtomIdx") else
                       list(problem.GetAtomIndices()) if hasattr(problem,"GetAtomIndices") else [])
                hints.append(dict(kind=kind,atom_indices=atoms,reason=problem.Message(),
                    action="核对指定原子的价态、键级、芳香性及母核连接；保持已通过的母核和修饰约束"))
    except Exception as exc:
        hints.append(dict(kind=type(exc).__name__,reason=str(exc),action="从提供的合法母核重新检查连接与取代"))
    return hints or [dict(kind="smiles_parse_error",reason="RDKit拒绝解析，未定位到更具体的语法/化学问题",
        action="从合法core_smiles重写连接，检查环号、括号、芳香原子和价态；不重复原字符串")]


def validation_issues(result):
    """Transform actual checker output into tasks, without selecting new sites."""
    if not result.get("smiles_valid"):
        return result.get("parse_diagnostics") or [dict(kind="smiles_parse_error",reason="SMILES未通过RDKit解析",
            action="检查环号/括号/价态，重新依据合法母核构造；不得原样重交")]
    issues=[]
    if not result.get("formula_match"):
        delta=result.get("actual_minus_target_elements") or {}
        issues.append(dict(kind="formula_mismatch",reason=f"实际{result.get('computed_formula')}，目标{result.get('target_formula')}",
            missing_elements={e:-n for e,n in delta.items() if n<0},excess_elements={e:n for e,n in delta.items() if n>0},
            action="按既定修饰种类/数量调整当前连通分子，不改目标分子式，不用点号拼接小分子补元素"))
    features=result.get("structure_features") or {}
    for name,expected in (features.get("expected_counts") or {}).items():
        actual=features["counts"][name]
        if actual!=expected:
            issues.append(dict(kind="group_count_mismatch",group=name,expected=expected,actual=actual,
                missing_count=max(0,expected-actual),excess_count=max(0,actual-expected),
                reason=f"完整结构{name}应为{expected}个，实际{actual}个（已计入母核自带基团）",
                action="修复对应基团数量；位点仍须遵守已给假设，缺位置证据不代表可以确证任意位点"))
    for key,kind in (("core_match","core_mismatch"),("molecule_scope","molecule_scope")):
        if result.get(key) not in (None,"pass","not_run"):
            issues.append(dict(kind=kind,reason=result.get("molecule_scope_reason") if key=="molecule_scope" else "当前结构未通过所选母核拓扑检查",
                action="保持指定母核，提交单一连通、中性闭壳层结构"))
    return issues


def structure_identity(smiles):
    """Ignore serialization/stereo changes; parse failures use exact stripped text."""
    from rdkit import Chem
    text=smiles.strip()
    mol=Chem.MolFromSmiles(text)
    if mol is None:return "raw:"+text
    Chem.RemoveStereochemistry(mol)
    return "mol:"+Chem.MolToSmiles(mol)


def failed_structure_history(state, records, allowed_ids=None):
    from .routing import usable_structure
    outputs={r["call_id"]:r["output"] for r in records if r.get("status")=="success" and r["tool"]=="validate_structure"
             and (allowed_ids is None or r["call_id"] in allowed_ids)}
    failed={}
    for attempt in state.attempt_history:
        if attempt.formula_review_round != state.formula_review_count:continue
        if attempt.stage_id!="S5" or not attempt.result:continue
        for c in attempt.result.candidates:
            if usable_structure(c):continue
            refs=[ref for ref in c.evidence_refs if ref in outputs]
            if not refs:continue  # A schema/reference error is not a chemical failure.
            output=outputs[refs[0]]
            identity=("raw:"+c.smiles.strip()) if not output.get("smiles_valid") else "mol:"+c.smiles
            key=(c.modification_candidate_id,identity)
            row=failed.setdefault(key,dict(candidate_id=c.candidate_id,modification_candidate_id=c.modification_candidate_id,
                smiles=c.smiles,identity=identity,first_attempt=attempt.attempt_number,evidence_refs=[],
                issues=output.get("validation_issues") or validation_issues(output)))
            row["evidence_refs"]=list(dict.fromkeys(row["evidence_refs"]+refs))
    return list(failed.values())


def assembly_repair_task(state, records, allowed_ids=None):
    history=failed_structure_history(state,records,allowed_ids)
    scaffolds={c.candidate_id:c for c in state.scaffold_assessment.candidates}
    formulas={f.candidate_id:f.formula for f in state.facts_result.fact_card.formula_candidates}
    targets=[]
    for mod in state.modification_assessment.candidates:
        sc=scaffolds[mod.scaffold_candidate_id]
        failures=[{k:v for k,v in row.items() if k not in ("identity","modification_candidate_id")}
                  for row in history if row["modification_candidate_id"]==mod.candidate_id]
        if not failures:continue
        targets.append(dict(modification_candidate_id=mod.candidate_id,target_formula=formulas[sc.formula_candidate_id],
            core_smiles=mod.core_smiles or sc.core_smiles,core_formula=mod.core_formula or sc.core_formula,
            modifications=[dict(name=m.name,count=m.count,position_candidates=list(m.position_candidates)) for m in mod.modifications],
            failed_structures=failures))
    return dict(task="只修复所列具体错误；保持母核和修饰约束，不重交同一方案下已失败的相同结构（换ID/换SMILES写法也不算修复）；已有通过候选继续保留",
        targets=targets,additional_model_calls=0,retry_budget_changed=False,
        exhausted_if_still_invalid="仍无法构造合法候选时明确保留缺口；不增加尝试次数，不伪造结构")
