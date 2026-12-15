"""Human labels derived from candidate lineage, never from sample answer tables."""
import re

from ..core.routing import usable_modification


CORE_NAMES={"flavonoid":"黄酮类", "flavone":"黄酮", "flavonol":"黄酮醇",
    "isoflavone":"异黄酮", "flavanone":"黄烷酮", "flavanonol":"二氢黄酮醇",
    "flavan-3-ol":"黄烷-3-醇", "chalcone":"查尔酮", "dihydrochalcone":"二氢查尔酮",
    "anthraquinone":"蒽醌", "stilbene":"芪", "stilbenoid":"芪类", "coumarin":"香豆素",
    "chromone":"色酮"}
MOD_NAMES={"hydroxy":"羟基", "methoxy":"甲氧基", "methyl":"甲基", "acetyl":"乙酰基",
    "hexosyl":"己糖基", "pentosyl":"戊糖基", "deoxyhexosyl":"脱氧己糖基", "galloyl":"没食子酰基"}


class CandidateLabels:
    def __init__(self,state):
        card=state.facts_result.fact_card if state.facts_result else None
        self.formulas={c.candidate_id:c for c in card.formula_candidates} if card else {}
        self.scaffolds={c.candidate_id:c for c in state.scaffold_assessment.candidates} if state.scaffold_assessment else {}
        self.mods={c.candidate_id:c for c in state.modification_assessment.candidates} if state.modification_assessment else {}
        self.structures={c.candidate_id:c for c in state.structure_candidates.candidates} if state.structure_candidates else {}
        self.numbers={cid:i+1 for i,cid in enumerate(self.structures)}
        self.matches=state.retrieval_result.search.matches if state.retrieval_result else ()
        self.names={}

    def core_name(self,scaffold):
        if scaffold is None:return "结构"
        key=scaffold.subtype or scaffold.family_id
        return CORE_NAMES.get(key,key)

    def formula(self,scaffold):
        formula=self.formulas.get(scaffold.formula_candidate_id) if scaffold else None
        return formula.formula if formula else "分子式未定"

    def library_name(self,structure):
        """Names require exact isomeric molecular identity in an actual R hit.

        Formula equality, candidate IDs and model prose cannot supply a name.
        No stereochemistry/salt stripping is used to force an identity match.
        """
        if structure.candidate_id in self.names:return self.names[structure.candidate_id]
        names={}
        if self.matches:
            try:
                from rdkit import Chem
                molecule=Chem.MolFromSmiles(structure.smiles)
                key=Chem.MolToSmiles(molecule) if molecule else None
                for match in self.matches:
                    if not match.smiles or match.formula_consistency=="conflict":continue
                    if match.formula and match.formula!=structure.computed_formula:continue
                    reference=Chem.MolFromSmiles(match.smiles)
                    if key and reference and key==Chem.MolToSmiles(reference):
                        names.setdefault(match.name,[]).append(dict(source=match.source,record_id=match.record_id,
                            source_sha256=match.source_sha256))
            except ImportError:pass
        # Multiple conflicting names are not resolved by picking the first hit.
        result=(next(iter(names)),next(iter(names.values()))) if len(names)==1 else (None,[])
        self.names[structure.candidate_id]=result
        return result

    def metadata(self,cid):
        structure=self.structures[cid]
        mod=self.mods.get(structure.modification_candidate_id)
        scaffold=self.scaffolds.get(mod.scaffold_candidate_id) if mod else None
        formula=structure.computed_formula or self.formula(scaffold)
        name,sources=self.library_name(structure)
        core=self.core_name(scaffold)
        description=name+"对应结构" if name else core+("" if core.endswith("类") else "类")+"结构"
        return dict(display_label=f"{description}候选{self.numbers[cid]}（{formula}）",
            compound_name=name,name_sources=sources,
            name_status="library_structure_mapping" if name else "unavailable")

    def label(self,kind,cid):
        if kind=="structure" and cid in self.structures:return self.metadata(cid)["display_label"]
        if kind=="formula" and cid in self.formulas:return self.formulas[cid].formula
        if kind=="scaffold" and cid in self.scaffolds:
            sc=self.scaffolds[cid]
            return f"{self.core_name(sc)}母核候选（{self.formula(sc)}）"
        if kind=="modification" and cid in self.mods:
            mod=self.mods[cid];sc=self.scaffolds.get(mod.scaffold_candidate_id)
            extra="、".join(f"{m.count}个{MOD_NAMES.get(m.name,m.name)}" for m in mod.modifications)
            return f"{self.core_name(sc)}修饰方案（附加{extra or '修饰未定'}；{self.formula(sc)}）"
        return cid

    def text(self,value):
        for cid,formula in self.formulas.items():
            fid=re.escape(cid);f=re.escape(formula.formula)
            value=re.sub(r"(?<![A-Za-z0-9_-])"+fid+r"\s+"+f+r"(?![A-Za-z0-9_])",lambda _:formula.formula,value)
            value=re.sub(r"(?<![A-Za-z0-9_])"+f+r"\s*([（(])\s*"+fid+r"\s*[，,]\s*",
                lambda match:formula.formula+match[1],value)
            value=re.sub(r"(?<![A-Za-z0-9_])"+f+r"\s*[（(]\s*"+fid+r"\s*[）)]",lambda _:formula.formula,value)
        labels={}
        for kind,items in (("formula",self.formulas),("scaffold",self.scaffolds),
                           ("modification",self.mods),("structure",self.structures)):
            for cid in items:
                labels.setdefault(cid,set()).add(self.label(kind,cid))
        unique={cid:next(iter(values)) for cid,values in labels.items() if len(values)==1}
        if not unique:return value
        pattern=r"(?<![A-Za-z0-9_-])(?:"+"|".join(re.escape(cid) for cid in sorted(unique,key=len,reverse=True))+r")(?![A-Za-z0-9_-])"
        return re.sub(pattern,lambda match:unique[match.group()],value)


def candidate_progress(state):
    """Expose retained upstream hypotheses without promoting them to structures."""
    labels=CandidateLabels(state)
    report=state.validation_report
    selected=set(report.selected_structure_ids) if report else set()
    ratings={a.target_id:a.model_self_rating_pct for a in report.synthesis.candidate_assessments
             if a.target_kind=="scaffold"} if report and report.synthesis else {}
    history=state.attempt_history
    # A backtrack starts a new scaffold assessment; do not revive old branches.
    scaffold_attempt=state.scaffold_assessment.attempt_id if state.scaffold_assessment else None
    start=next((i+1 for i,a in reversed(list(enumerate(history))) if a.attempt_id==scaffold_attempt),0)
    mods={c.candidate_id:c for a in history[start:] if a.stage_id=="S4" and a.result
          for c in a.result.candidates}
    mods.update(labels.mods)  # Current validated snapshots override failed revisions.
    rows=[]
    for sc in labels.scaffolds.values():
        plans=[c for c in mods.values() if c.scaffold_candidate_id==sc.candidate_id]
        structures=[c for c in labels.structures.values() if c.candidate_id in selected
            and c.modification_candidate_id in mods and mods[c.modification_candidate_id].scaffold_candidate_id==sc.candidate_id]
        checks=[t for c in plans for t in c.consistency_checks if t.status!="pass"]
        reasons=list(dict.fromkeys(t.reason for t in checks))
        reasons+=list(dict.fromkeys(e for c in plans if c.peak_audit for e in c.peak_audit.annotation_errors))
        if structures:status="retained_structure";reason=f"已形成{len(structures)}个最终结构候选；仍未确证"
        elif any(usable_modification(c) for c in plans):
            status="no_valid_structure";reason="已有可用修饰方案，尚未交付通过检查的结构；结构生成和校验结果见审计"
        elif plans:
            status="modification_not_ready";reason="修饰方案尚未通过必要检查；"+"；".join(reasons)
        else:status="no_modification_proposal";reason="未提交修饰方案；未生成结构不等于化学排除"
        branch=next((b for b in state.modification_assessment.branches if b.target_id==sc.candidate_id),None) if state.modification_assessment else None
        if not structures and branch and branch.status=="budget_exhausted":reason+="；本分支补分析预算已耗尽，缺口保留"
        if not structures and state.structure_candidates and any(b.target_id in {c.candidate_id for c in plans}
                and b.status=="budget_exhausted" for b in state.structure_candidates.branches):
            reason+="；结构生成修复预算已耗尽，未将该母核视为化学排除"
        # Show actual m/z in the user-facing reason, retaining original check text in audits.
        for peak in state.spectrum.peaks:
            reason=reason.replace(peak.peak_id,"m/z "+str(peak.mz))
        rows.append(dict(scaffold_candidate_id=sc.candidate_id,display_label=labels.label("scaffold",sc.candidate_id),
            model_self_rating_pct=float(ratings[sc.candidate_id]) if ratings.get(sc.candidate_id) is not None else None,
            status=status,reason=reason,retained_structure_ids=[c.candidate_id for c in structures],
            retained_structure_labels=[labels.label("structure",c.candidate_id) for c in structures]))
    return rows
