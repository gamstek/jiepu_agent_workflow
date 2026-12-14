"""Small explicit rule contracts. Unmapped prose remains unverified."""
import re

SOURCE="skills/flavonoid-msms/rules/diagnostic-ions.md"
KETONE_TYPES=("flavone","flavonol","flavanone","flavanonol","isoflavone")
CATALOG={
    "DI-1":dict(ion_formula="C7H5O4",charge=1,subtypes=KETONE_TYPES,region="A_ring",
        meaning="153.0182对应A环双羟基与C4酮的候选条件；不确认具体位点或机制"),
    "DI-2":dict(ion_formula="C8H7O4",charge=1,subtypes=KETONE_TYPES,region="A_ring",
        meaning="167.0339对应A环OH/OMe与C4酮的候选条件；不确认具体位点或机制"),
    "DI-3":dict(ion_formula="C8H7O3",charge=1,subtypes=("flavan-3-ol",),region="A_ring",
        meaning="151.0390对应无C4酮黄烷醇的A环双羟基候选条件；不确认位点或机制")}


def catalog(rule_sources):
    return [dict(rule_ref=ref,rule_key=key,**definition) for ref,source in rule_sources.items() if source==SOURCE
            for key,definition in CATALOG.items()]


def check_claims(assignment,fragment,rule_sources,subtype):
    claims=assignment.get("rule_claims") or ()
    if not claims:
        return [dict(check_id=assignment["peak_id"]+":rule-unverified",target_id=assignment["peak_id"],status="unknown",
            reason="只有规则文件引用；未提交可程序核对的条款，不视为规则已支持具体归属",evidence_refs=[])]
    checks=[]
    for i,claim in enumerate(claims):
        ref,key=claim["rule_ref"],claim["rule_key"]
        definition=CATALOG.get(key) if rule_sources.get(ref)==SOURCE else None
        if ref not in assignment.get("rule_refs",()):status,reason="fail","条款引用须同时属于本归属的rule_refs"
        elif definition is None:status,reason="unknown","本条款尚无程序定义；不默认支持，也不据此排除母核"
        elif fragment is None:status,reason="fail","缺少本峰的有效碎片分子式候选"
        elif fragment["ion_formula"]!=definition["ion_formula"] or fragment["charge"]!=definition["charge"]:
            status,reason="fail",f"{key}要求{definition['ion_formula']}、电荷{definition['charge']}；本峰为{fragment['ion_formula']}、电荷{fragment['charge']}"
        elif subtype is None:status,reason="unknown","未提供已检查的母核亚型，条款适用性未完成核对"
        elif subtype not in definition["subtypes"] or assignment.get("region")!=definition["region"]:
            status,reason="fail",f"{key}的母核/来源侧条件不满足；不是家族化学否决"
        else:status,reason="pass",definition["meaning"]+"；在输入极性及当前候选假设下核对，不证明实测机制"
        checks.append(dict(check_id=f"{assignment['peak_id']}:rule-{i}",target_id=assignment["peak_id"],status=status,
            reason=reason,evidence_refs=[ref] if ref in rule_sources else []))
    return checks


def unsupported_diagnostic_statement(text,refs,rule_sources):
    """Catch one observed citation mismatch, not arbitrary chemical semantics."""
    cited=[rule_sources[r] for r in refs if r in rule_sources]
    if not cited or set(cited)!={SOURCE}:return False
    # Separately bracketed A/B explanations have their own ion annotations.
    # Do not split at ordinary commas inside a position list or a peak label.
    for sentence in re.split(r"[。；;\n]|(?<=[）)])\s*[、，,]\s*(?=[AB]环)",text):
        if not ("137.023" in sentence and "A环" in sentence):continue
        if not re.search(r"(?:双|二|2)[个\s-]*(?:羟基|OH)",sentence,re.I):continue
        if re.search(r"(?:不支持|不能|不可|未确认|不能确认|不证明|不足以|并非)",sentence):continue
        return True
    return False
