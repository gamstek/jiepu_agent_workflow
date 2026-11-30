"""Recorded, bounded checks adapted from the project's existing decoding rules.

Template compatibility and mass-difference paths are evidence for hypotheses;
neither proves a scaffold or an actual fragmentation mechanism.
"""
import hashlib
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal


# Neutral, unsubstituted cores. The library is deliberately finite: lack of a
# decomposition is out_of_scope, never a universal chemical rejection.
CORE_TEMPLATES = {
    "flavone": ("flavonoid", "C15H10O2"),
    "flavonol": ("flavonoid", "C15H10O3"),
    "isoflavone": ("flavonoid", "C15H10O2"),
    "flavanone": ("flavonoid", "C15H12O2"),
    "flavanonol": ("flavonoid", "C15H12O3"),
    "flavan-3-ol": ("flavonoid", "C15H14O2"),
    "chalcone": ("flavonoid", "C15H12O"),
    "dihydrochalcone": ("flavonoid", "C15H14O"),
    "anthraquinone": ("anthraquinone", "C14H8O2"),
    "stilbene": ("stilbenoid", "C14H12"),
    "coumarin": ("coumarin", "C9H6O2"),
    "chromone": ("chromone", "C9H6O2"),
}
CORE_SMILES = {
    "flavone": "O=c1cc(-c2ccccc2)oc2ccccc12",
    "flavonol": "O=c1c(O)c(-c2ccccc2)oc2ccccc12",
    "isoflavone": "O=c1c(-c2ccccc2)coc2ccccc12",
    "flavanone": "O=C1CC(c2ccccc2)Oc2ccccc21",
    "flavanonol": "O=C1C(O)C(c2ccccc2)Oc2ccccc21",
    "flavan-3-ol": "OC1Cc2ccccc2OC1c1ccccc1",
    "chalcone": "O=C(C=Cc1ccccc1)c1ccccc1",
    "dihydrochalcone": "O=C(CCc1ccccc1)c1ccccc1",
    "anthraquinone": "O=C1c2ccccc2C(=O)c2ccccc21",
    "stilbene": "c1ccccc1C=Cc1ccccc1",
    "coumarin": "O=c1ccc2ccccc2o1",
    "chromone": "O=c1ccoc2ccccc12",
}
# Net elemental changes on a neutral core; sites are not decided here.
MODIFICATIONS = {
    "hydroxy": ({"O": 1}, 12), "methoxy": ({"C": 1, "H": 2, "O": 1}, 8),
    "methyl": ({"C": 1, "H": 2}, 4), "acetyl": ({"C": 2, "H": 2, "O": 1}, 3),
    "hexosyl": ({"C": 6, "H": 10, "O": 5}, 2),
    "pentosyl": ({"C": 5, "H": 8, "O": 4}, 2),
    "deoxyhexosyl": ({"C": 6, "H": 10, "O": 4}, 2),
    "galloyl": ({"C": 7, "H": 4, "O": 4}, 2),
}
MOD_ALIASES = {"羟基": "hydroxy", "甲氧基": "methoxy", "甲基": "methyl", "乙酰基": "acetyl",
               "己糖基": "hexosyl", "戊糖基": "pentosyl", "脱氧己糖基": "deoxyhexosyl", "没食子酰基": "galloyl"}


def formula_program_checks(formulas, adduct, observed_status, ppm_tolerance=5.0,precursor_mz=None,peaks=(),fragment_support=(),precursor_hypotheses=()):
    from .calculations import formula_counts
    rows = []
    neutral_assumption = adduct in ("[M+H]+", "[M-H]-", "[M+Na]+", "[M+K]+", "[M+NH4]+")
    for f in formulas:
        counts = formula_counts(f["formula"])
        applicable = neutral_assumption and set(counts) <= {"C", "H", "N", "O"}
        mass_ok = float(f["ppm_abs"]) <= ppm_tolerance
        tests = [dict(name="precursor_ppm", status="pass" if mass_ok else "fail",
                      reason=f"前体质量检查{'通过' if mass_ok else '未通过'}：实际偏差{f['ppm_abs']}ppm，"
                             f"{'不超过' if mass_ok else '超过'}容差{ppm_tolerance}ppm")]
        dbe = Decimal(str(f["dbe"]))
        integer_dbe = dbe == dbe.to_integral_value()
        tests.append(dict(name="closed_shell_integer_dbe", status=("pass" if integer_dbe else "fail") if applicable else "unknown",
            reason=(f"DBE={dbe}，为{'整数' if integer_dbe else '非整数'}；"
                    f"{'通过' if integer_dbe else '未通过'}闭壳层CHNO中性分子的DBE整数性检查（不适用于自由基）") if applicable else
                f"DBE={dbe}；当前组成或声明加合物超出本项闭壳层CHNO中性假设的适用范围，未判定，不据此排除"))
        nominal = sum(counts.get(e, 0) * mass for e, mass in {"C": 12, "H": 1, "N": 14, "O": 16}.items())
        nitrogen = counts.get("N",0)
        parity_ok = nominal % 2 == nitrogen % 2
        parity = lambda value:"奇数" if value%2 else "偶数"
        tests.append(dict(name="neutral_nitrogen_rule", status=("pass" if parity_ok else "fail") if applicable else "unknown",
            reason=(f"中性标称质量{nominal}（{parity(nominal)}），N={nitrogen}（{parity(nitrogen)}），"
                    f"奇偶性{'一致' if parity_ok else '不一致'}；{'通过' if parity_ok else '未通过'}闭壳层CHNO中性分子的氮规则检查") if applicable else
                "当前组成或声明加合物超出本项闭壳层CHNO中性假设的适用范围，氮规则未判定，不据此排除"))
        hydrogen, bound = counts.get("H",0), 2*counts.get("C",0)+nitrogen+2
        tests.append(dict(name="hydrogen_valence_bound", status=("pass" if hydrogen <= bound else "fail") if applicable else "unknown",
            reason=(f"H={hydrogen}，常规价态上限2C+N+2={bound}；{'通过' if hydrogen<=bound else '未通过'}闭壳层CHNO氢数上限检查") if applicable else
                "当前组成或声明加合物超出本项闭壳层CHNO常规价态的适用范围，氢数上限未判定，不据此排除"))
        tests.append(dict(name="observed_isotope_comparison", status="unknown", reason=(
            "实测包络缺失或未归属，不能用理论模式当实测支持" if observed_status != "available" else "尚无经过验证的同位素包络比较器")))
        support = next((s for s in fragment_support if s["formula_candidate_id"] == f["candidate_id"]), {})
        hypothesis_only = (f.get("origin") == "fragment_hypothesis" and f.get("mass_conflict") is True
            and len(set(f.get("support_peak_ids", ()))) >= 2
            and set(f["support_peak_ids"]) <= set(support.get("strong_matched_peak_ids", ())))
        eligible = not any(t["status"] == "fail" and not (hypothesis_only and t["name"] == "precursor_ppm") for t in tests)
        rows.append(dict(candidate_id=f["candidate_id"], formula=f["formula"], precursor_hypothesis_id=f.get("precursor_hypothesis_id"), checks=tests,
                         eligible=eligible, scope="mass_conflict_hypothesis_only" if hypothesis_only else "standard_mass_window"))
    from .input_checks import input_consistency
    diagnostics=[]
    for h in precursor_hypotheses:
        ids={f["candidate_id"] for f in formulas if f.get("precursor_hypothesis_id")==h["hypothesis_id"]}
        eligible_ids={r["candidate_id"] for r in rows if r["eligible"] and r["candidate_id"] in ids}
        matched={pid for r in fragment_support if r["formula_candidate_id"] in eligible_ids for pid in r["strong_matched_peak_ids"]}
        diagnostics.append(dict(hypothesis_id=h["hypothesis_id"],mass_convention=h.get("mass_convention","ion_mz"),
            mz=h["mz"],neutral_mass=h["neutral_mass"],confirmed=h.get("confirmed",False),
            eligible_formula_ids=sorted(eligible_ids),strong_matched_peak_ids=sorted(matched),
            matched_strong_intensity_pct=sum(float(p["relative_intensity_pct"]) for p in peaks if p["peak_id"] in matched),
            input_consistency=input_consistency(h["mz"],adduct,peaks,[r for r in rows if r["candidate_id"] in ids],
                [r for r in fragment_support if r["formula_candidate_id"] in ids])))
    consistency=input_consistency(precursor_mz,adduct,peaks,rows,fragment_support)
    if len(diagnostics)>1:
        consistency=dict(status="needs_review",automatic_correction=False,
            warnings=[dict(code="mass_convention_ambiguous",reason="原始质量字段含义未明确，已分别计算离子m/z和中性质量假设",
                action="对照hypothesis_comparison的合格公式、强峰支持及逐假设输入提示选择候选；不自动改写原始字段，不把计算吻合当实测确证")],
            scope="比较条件假设；支持峰数/强度不是置信概率，不放宽公式或碎片ppm门槛")
    return {"assumption": "per-hypothesis adduct -> closed-shell neutral CHNO where applicable",
            "adduct_confirmation": "unknown", "candidates": rows,
            "hypothesis_comparison":diagnostics,"input_consistency":consistency}


def core_decompositions(target_formula, core_formula, max_results=12):
    from .calculations import formula_counts
    target, core = formula_counts(target_formula), formula_counts(core_formula)
    if set(target) - {"C", "H", "O"} or any(target.get(e, 0) < n for e, n in core.items()):
        return []
    remaining = tuple(target.get(e, 0)-core.get(e, 0) for e in ("C", "H", "O"))
    # Carbon-bearing modifications first, hydroxyl oxygen is solved exactly last.
    items = [(name, delta, limit) for name, (delta, limit) in MODIFICATIONS.items() if name != "hydroxy"]
    results = []

    def search(index, left, parts):
        if len(results) >= max_results:
            return
        if index == len(items):
            if left[0] or left[1] or not 0 <= left[2] <= MODIFICATIONS["hydroxy"][1]:
                return
            chosen = parts + ([("hydroxy", left[2])] if left[2] else [])
            option=dict(core_formula=core_formula, modifications=[dict(name=name, count=n,
                element_deltas=[dict(element=e, count=v) for e, v in MODIFICATIONS[name][0].items()]) for name, n in chosen])
            option["option_id"]="comp-"+hashlib.sha256(json.dumps(option,sort_keys=True).encode()).hexdigest()[:12]
            results.append(option)
            return
        name, delta, limit = items[index]
        v = tuple(delta.get(e, 0) for e in ("C", "H", "O"))
        bound = min([limit] + [left[i]//n for i, n in enumerate(v) if n])
        for n in range(bound + 1):
            search(index+1, tuple(left[i]-n*v[i] for i in range(3)), parts+([(name, n)] if n else []))
    search(0, remaining, [])
    return results


def scaffold_screen(formulas, peaks, adduct, formula_losses=(), channel_ppm_tol=15.0):
    from .calculations import calc,format_formula
    from .spectrum_evidence import channel_evidence, representative_channel_hits
    rows = []
    channel_cache = {}
    for f in formulas:
        for subtype, (family, core) in CORE_TEMPLATES.items():
            options = core_decompositions(f["formula"], core)
            if not options:
                continue
            table = calc._CLASS_TO_TABLE.get(subtype)
            # The existing channel matcher is evidence only, not its old global
            # REJECT/score machinery. Its required 0-100 intensity scale is explicit.
            if table not in channel_cache:
                channel_cache[table] = channel_evidence(calc, table, peaks, adduct, ppm_tol=channel_ppm_tol)
            hits, contrasts, missing = channel_cache[table]
            ratios = []
            for i, a in enumerate(hits):
                for b in hits[i+1:]:
                    if a["compound"] == b["compound"] and a["channel"] != b["channel"] and b["obs_int"] and b["table_int"]:
                        ratios.append(dict(channels=[a["channel"], b["channel"]], compound=a["compound"],
                            observed_ratio=a["obs_int"]/b["obs_int"], reference_ratio=a["table_int"]/b["table_int"],
                            role="soft_reference_only; instrument/energy may differ"))
            unit_matches=[]
            for option in options:
                for m in option["modifications"]:
                    delta=MODIFICATIONS[m["name"]][0]
                    if any(n<0 for n in delta.values()):continue
                    unit_formula=format_formula(delta)
                    for loss in formula_losses:
                        if loss["formula_candidate_id"]==f["candidate_id"] and loss["from_fragment_id"] is None and loss["loss_formula"]==unit_formula:
                            unit_matches.append(dict(option_id=option["option_id"],modification=m["name"],
                                loss_formula=unit_formula,loss_candidate_id=loss["candidate_id"],
                                observation_id=loss["observation_id"],to_fragment_id=loss["to_fragment_id"],
                                error_mda=loss["error_mda"],interpretation="unit composition matches a direct loss; mechanism/site unverified"))
            rows.append(dict(formula_candidate_id=f["candidate_id"], family_id=family, subtype=subtype,
                core_formula=core, composition_options=options, diagnostic_hits=representative_channel_hits(hits,16),
                diagnostic_reference_hit_count=len(hits),unique_reported_diagnostic_mz_count=len({h["obs_mz"] for h in hits}),
                contrasting_channels=contrasts[:8], intensity_ratios=ratios[:12],direct_unit_loss_matches=unit_matches,
                missing_peak_applicability=missing,
                channel_ppm_tolerance=channel_ppm_tol,
                weak_diagnostic_hits=representative_channel_hits([h for h in hits if h["obs_int"]<=3],6),
                weak_diagnostic_peak_count=len({h["obs_mz"] for h in hits if h["obs_int"]<=3})))
    rows.sort(key=lambda r:(-len({m["modification"] for m in r["direct_unit_loss_matches"]}),-r["unique_reported_diagnostic_mz_count"]))
    coverage=[]
    for f in formulas:
        count=sum(r["formula_candidate_id"]==f["candidate_id"] for r in rows)
        coverage.append(dict(formula_candidate_id=f["candidate_id"],status="covered" if count else "out_of_scope",
            template_count=count,reason="存在有限模板拆分方案，尚非家族确证" if count else
            "当前CHO母核/修饰模板未覆盖该组成；须审查模板外母核定义，不能作为化学排除"))
    from .scaffold_constraints import registered_pair_constraints
    return dict(scope="有限CHO母核/净修饰模板；未列出或无组合不等于化学排除；诊断表仅为证据参考",
                core_pair_constraints=registered_pair_constraints(formulas),
                channel_matching=dict(ppm_tolerance=channel_ppm_tol,absolute_floor_mda=5,
                    weak_intensity_gate="recorded_not_required",fragment_formula_search_is_independent=True),
                template_coverage=coverage,formula_definitions=[dict(candidate_id=f["candidate_id"],formula=f["formula"]) for f in formulas],
                rows=rows, catalog=[dict(subtype=s, family_id=f, core_formula=c,core_smiles=CORE_SMILES[s],
                    definition_source="registered",selection_field="subtype") for s, (f,c) in CORE_TEMPLATES.items()])


def validate_core_definition(core_formula, core_smiles, target_formula, subtype=None, family_id=None):
    """Check a proposed core definition, not its chemical interpretation."""
    from .calculations import formula_counts
    if not core_formula or not core_smiles:
        return dict(status="unknown",reason="模板外母核须同时提供core_formula和core_smiles；缺定义不构成家族反证")
    try:
        from rdkit import Chem
        from rdkit.Chem import rdMolDescriptors
    except ImportError:
        return dict(status="unavailable",reason="RDKit不可用，无法核对模板外母核定义")
    try:
        counts,target=formula_counts(core_formula),formula_counts(target_formula)
        mol=Chem.MolFromSmiles(core_smiles)
        if mol is None:
            raise ValueError("母核SMILES无法解析")
        if len(Chem.GetMolFrags(mol))!=1 or Chem.GetFormalCharge(mol) or any(a.GetNumRadicalElectrons() for a in mol.GetAtoms()):
            raise ValueError("当前母核定义须为单一连通、中性闭壳层结构")
        actual=rdMolDescriptors.CalcMolFormula(mol)
        if formula_counts(actual)!=counts:
            raise ValueError(f"母核SMILES计算式{actual}与core_formula={core_formula}不一致")
        if any(n>target.get(e,0) for e,n in counts.items()):
            raise ValueError("母核元素数超过目标分子式")
        if subtype in CORE_TEMPLATES:
            family,registered=CORE_TEMPLATES[subtype]
            known=Chem.MolFromSmiles(CORE_SMILES[subtype])
            if (family_id is not None and family_id!=family) or counts!=formula_counts(registered) or not (
                mol.GetNumAtoms()==known.GetNumAtoms() and mol.GetNumBonds()==known.GetNumBonds()
                and mol.HasSubstructMatch(known) and known.HasSubstructMatch(mol)):
                raise ValueError("已登记亚型不能被不同家族、分子式或拓扑替换；模板外提案须使用独立亚型名")
        Chem.RemoveStereochemistry(mol)
        return dict(status="pass",reason="母核SMILES合法、单一中性闭壳层、公式一致且元素不超目标；仅为定义一致性，不验证家族、位点或谱图机理",
                    core_formula=core_formula,core_smiles=Chem.MolToSmiles(mol))
    except ValueError as exc:
        return dict(status="fail",reason=str(exc)+"；仅为本提案错误，不否决家族")


def evaluate_scaffold(candidate, screen):
    subtype=candidate["subtype"]
    # A combined label must be split into separate proposals, not used as an
    # unregistered identity that can later be rebound to a different core.
    mentions={s for s in CORE_TEMPLATES if re.search(r"(?<![a-z0-9])"+re.escape(s)+r"(?![a-z0-9])",subtype.lower())}
    identity_error=("多个已登记母核不能合写为一个subtype；分别选择catalog中的精确ID" if len(mentions)>1
        and re.search(r"\bor\b|/|或",subtype.lower()) else None)
    if subtype in CORE_TEMPLATES and candidate["family_id"]!=CORE_TEMPLATES[subtype][0]:
        identity_error="family_id与已登记subtype不一致；按catalog修复提案，不否决家族"
    if identity_error:
        return dict(applicability="needs_review",tool_verdict="not_run",composition_options=[],
            checks=[dict(name="subtype_identity",status="fail",reason=identity_error)])
    from .scaffold_constraints import core_element_excess
    target=next((f["formula"] for f in screen.get("formula_definitions",())
                 if f["candidate_id"]==candidate["formula_candidate_id"]),"")
    core=CORE_TEMPLATES[subtype][1] if subtype in CORE_TEMPLATES else candidate.get("core_formula")
    excess=core_element_excess(target,core)
    if excess:
        reason="母核元素数超过目标分子式："+"；".join(f"{e}:core={v['core']},target={v['target']}" for e,v in excess.items())
        return dict(applicability="needs_review",tool_verdict="not_run",composition_options=[],
            proposal_failure_code="core_exceeds_target",element_excess=excess,
            checks=[dict(name="generic_core_definition",status="fail",reason=reason+"；该组合不能通过改ID或重复定义修复，须换有依据的母核/母式组合；不否决其他假设")])
    matches = [r for r in screen["rows"] if r["formula_candidate_id"] == candidate["formula_candidate_id"]
               and r["subtype"] == candidate["subtype"] and r["family_id"] == candidate["family_id"]]
    registered=screen.get("catalog",())
    definition=next((r for r in registered if r["subtype"]==subtype),None)
    if subtype in CORE_TEMPLATES:
        definition=dict(subtype=subtype,family_id=CORE_TEMPLATES[subtype][0],
            core_formula=CORE_TEMPLATES[subtype][1],core_smiles=CORE_SMILES[subtype])
        # Legacy/redundant definitions are checked, never silently overwritten.
        # Normal registered selections omit these fields and use this registry.
        if candidate.get("core_formula") or candidate.get("core_smiles"):
            target=next((f["formula"] for f in screen.get("formula_definitions",())
                         if f["candidate_id"]==candidate["formula_candidate_id"]),"")
            supplied=validate_core_definition(candidate.get("core_formula") or definition["core_formula"],
                candidate.get("core_smiles") or definition["core_smiles"],target,subtype,candidate["family_id"])
            if supplied["status"]!="pass":
                return dict(applicability="needs_review",tool_verdict="not_run",composition_options=[],
                    registered_definition=definition,checks=[dict(name="generic_core_definition",
                    status=supplied["status"],reason=supplied["reason"]+"；已登记母核只选择subtype，省略手写定义后重试")])
    if not matches:
        checks=[dict(name="template_applicability", status="unknown", reason="该候选不在当前母核/修饰模板覆盖范围，不能默认适用或硬否决")]
        coverage=next((f for f in screen.get("formula_definitions",()) if f["candidate_id"]==candidate["formula_candidate_id"]),None)
        generic=validate_core_definition(definition["core_formula"] if definition else candidate.get("core_formula"),
            definition["core_smiles"] if definition else candidate.get("core_smiles"),
            coverage["formula"] if coverage else "",candidate["subtype"],candidate["family_id"])
        checks.append(dict(name="generic_core_definition",status=generic["status"],reason=generic["reason"]))
        return dict(applicability="needs_review", tool_verdict="not_run", composition_options=[], checks=checks,
                    core_formula=generic.get("core_formula"),core_smiles=generic.get("core_smiles"))
    row = matches[0]
    return dict(applicability="applicable", tool_verdict="support" if any(h.get("legacy_intensity_plausible",True) for h in row["diagnostic_hits"]) else "weak",
        core_formula=row["core_formula"],core_smiles=CORE_SMILES[row["subtype"]],
        composition_options=row["composition_options"], checks=[
            dict(name="template_applicability", status="pass", reason="候选家族、亚型及元素组成处于当前有限模板覆盖范围"),
            dict(name="core_plus_modifications", status="pass", reason=f"找到{len(row['composition_options'])}个元素平衡的组分方案；未验证连接位置"),
            dict(name="diagnostic_channels", status="pass" if row["diagnostic_hits"] else "unknown",
                 reason=f"同极性参考条目命中{row['diagnostic_reference_hit_count']}条，涉及{row['unique_reported_diagnostic_mz_count']}个m/z，其中{row.get('weak_diagnostic_peak_count',0)}个弱峰；窗口为{row.get('channel_ppm_tolerance',15)}ppm与5mDa中较宽者；重复参考条目不是独立实验峰，弱峰/强度表只作软参考"),
            dict(name="collision_energy_comparison", status="unknown", reason="未建立可比的分能量通道记录，不能根据合并谱推断能量变化")],
        diagnostic_hits=row["diagnostic_hits"], intensity_ratios=row["intensity_ratios"],
        missing_peak_applicability=row.get("missing_peak_applicability",dict(status="unverified",hard_veto_allowed=False)))


def formula_loss_candidates(formulas, fragments, losses, adduct):
    from .calculations import calc, formula_counts, format_formula
    if adduct not in ("[M+H]+", "[M-H]-"):
        return {"rows":[],"status":"unavailable","scope":"当前元素差量只支持单质子化/去质子化离子，其他加合类型未执行"}
    if not formulas or not fragments or not losses:
        return {"rows":[],"status":"not_run","scope":"缺少母分子式、碎片式或质量差记录，未执行元素差量搜索"}
    parents={f["candidate_id"]:formula_counts(f["formula"]) for f in formulas}
    hypotheses={f["candidate_id"]:f.get("precursor_hypothesis_id") for f in formulas}
    for counts in parents.values():counts["H"]=counts.get("H",0)+(1 if adduct.endswith("+") else -1)
    by_peak=defaultdict(list)
    for f in fragments:by_peak[f["peak_id"]].append(f)
    rows=[]
    for loss in losses:
        for target in by_peak[loss["to_peak_id"]]:
            fid=target["formula_candidate_id"]
            if fid not in parents:continue
            if hypotheses[fid] is not None and loss.get("precursor_hypothesis_id") != hypotheses[fid]:continue
            sources=[None] if loss["from_peak_id"] is None else [f for f in by_peak[loss["from_peak_id"]] if f["formula_candidate_id"]==fid]
            for source in sources:
                a=formula_counts(source["ion_formula"]) if source else parents[fid]
                b=formula_counts(target["ion_formula"])
                delta={e:a.get(e,0)-b.get(e,0) for e in set(a)|set(b)}
                if any(n<0 for n in delta.values()) or not any(delta.values()):continue
                exact=calc._cf.calc_exact_mass(delta)
                error=abs(float(loss["delta_da"])-exact)*1000
                if error>float(loss["tolerance_mda"]):continue
                key=f"{loss['observation_id']}:{fid}:{source['candidate_id'] if source else 'precursor'}:{target['candidate_id']}"
                rows.append(dict(candidate_id="floss-"+hashlib.sha256(key.encode()).hexdigest()[:12],
                    observation_id=loss["observation_id"],formula_candidate_id=fid,from_fragment_id=source["candidate_id"] if source else None,
                    to_fragment_id=target["candidate_id"],loss_formula=format_formula(delta),exact_mass=exact,error_mda=error,
                    library_match_status=loss["match_status"]))
    return {"rows":rows,"status":"available" if rows else "no_match",
        "scope":"同一母分子候选下离子式相减并核对精确质量；原库no_match不变，新增项仅为组成差量候选"}


def basic_peak_relationships(losses, formula_losses=()):
    """Untruncated relation edges for all S1 formulas; no path search or core choice."""
    by_loss=defaultdict(list)
    for f in formula_losses:by_loss[f["observation_id"]].append(f)
    edges=[dict(observation_id=n["observation_id"],from_peak_id=n["from_peak_id"],to_peak_id=n["to_peak_id"],
        precursor_hypothesis_id=n.get("precursor_hypothesis_id"),
        delta_da=n["delta_da"],library_match_status=n["match_status"],
        library_loss_formulas=[m["formula"] for m in n["matches"]],
        formula_loss_candidate_ids=[f["candidate_id"] for f in by_loss[n["observation_id"]]])
        for n in losses if n["matches"] or by_loss[n["observation_id"]]]
    return dict(status="available" if edges else "no_match" if losses else "not_run",edges=edges,
        scope="全部S1母式的库匹配/元素差量基础连接图；保留条件候选，不截断边、不搜索路径、不判母核或实际裂解顺序")


def fragment_relationships(losses=(), peak_intensities=None, max_paths=80, max_depth=3, formula_losses=(), basic_relationships=None):
    # Legacy/offline callers may build the graph here. Production S3 must read
    # the S1 graph, then apply its active formulas before spending path budgets.
    graph=basic_relationships if basic_relationships is not None else basic_peak_relationships(losses,formula_losses)
    peak_intensities=peak_intensities or {}
    candidates={f["candidate_id"]:f for f in formula_losses}
    edges=[]
    for n in graph["edges"]:
        selected=[candidates[cid] for cid in n["formula_loss_candidate_ids"] if cid in candidates]
        if n["library_loss_formulas"] or selected:
            matches=[dict(formula=f) for f in n["library_loss_formulas"]]
            existing={m["formula"] for m in matches}
            matches += [dict(formula=f["loss_formula"]) for f in selected if f["loss_formula"] not in existing]
            edges.append(dict(observation_id=n["observation_id"],from_peak_id=n["from_peak_id"],to_peak_id=n["to_peak_id"],
                precursor_hypothesis_id=n.get("precursor_hypothesis_id"),
                delta_da=n["delta_da"],match_status=n["library_match_status"],matches=matches,
                formula_ids={f["formula_candidate_id"] for f in selected}))
    outgoing, incoming = defaultdict(list), defaultdict(list)
    for n in edges:
        outgoing[n["from_peak_id"]].append(n); incoming[n["to_peak_id"]].append(n)
    paths = []
    expanded = 0
    def walk(node, route):
        nonlocal expanded
        if len(route) >= max_depth or expanded >= 6000:
            return
        for edge in outgoing[node]:
            if route and edge["precursor_hypothesis_id"]!=route[0]["precursor_hypothesis_id"]:continue
            if expanded >= 6000:
                break
            expanded += 1
            chain = route+[edge]
            if len(chain) >= 2:
                labels = [[m["formula"] for m in n["matches"]] for n in chain]
                counts = Counter(x for terms in labels for x in set(terms))
                ids = [n["observation_id"] for n in chain]
                conditioned=[n["formula_ids"] for n in chain if n["formula_ids"]]
                shared=set.intersection(*conditioned) if conditioned else set()
                if conditioned and not shared:continue
                paths.append(dict(path_id="path-"+hashlib.sha256("/".join(ids).encode()).hexdigest()[:12],
                    precursor_hypothesis_id=chain[0]["precursor_hypothesis_id"],
                    peak_ids=[chain[0]["from_peak_id"]]+[n["to_peak_id"] for n in chain], loss_ids=ids,
                    possible_loss_formulas=labels, net_loss_da=sum(float(n["delta_da"]) for n in chain),
                    repeated_loss_formulas=[x for x,n in counts.items() if n > 1],formula_candidate_ids=sorted(shared)))
                paths[-1]["edge_evidence_kinds"]=["library_match" if n["match_status"]=="available" else "formula_difference" for n in chain]
            walk(edge["to_peak_id"], chain)
    for node in tuple(outgoing):
        walk(node, [])
    paths.sort(key=lambda p:("formula_difference" in p["edge_evidence_kinds"],p["peak_ids"][0] is not None,
        not bool(p["repeated_loss_formulas"]),len(p["loss_ids"]),
        -sum(peak_intensities.get(pid,0) for pid in p["peak_ids"] if pid),p["path_id"]))
    endpoints = Counter((p["peak_ids"][0],p["peak_ids"][-1]) for p in paths)
    for n in edges:
        endpoints[(n["from_peak_id"],n["to_peak_id"])] += 1
    return dict(paths=paths[:max_paths], branch_peak_ids=[p for p, es in outgoing.items() if len(es)>1],
        convergence_peak_ids=[p for p,es in incoming.items() if len(es)>1],
        ambiguous_endpoint_pairs=[list(pair) for pair,count in endpoints.items() if count>1],
        scope=f"仅已计算峰、库匹配或经元素差量核对的质量差；最多{max_depth}级、输出前{max_paths}条路径，最多展开6000条边（本次{expanded}）；路径不是机制确证")


def modification_plan_check(core_formula, modifications, target_formula, allowed_core_formulas, allowed_compositions=None,
                            validated_core_smiles=None,core_subtype=None,family_id=None,
                            inherited_core_formula=None,inherited_core_smiles=None):
    from .calculations import composition_check,formula_counts
    composition = composition_check(core_formula, modifications, target_formula) if core_formula else dict(
        matches=None,computed_formula=None,target_formula=target_formula)
    identity = []
    total_counts=Counter()
    for m in modifications:total_counts[MOD_ALIASES.get(m["name"],m["name"])]+=m["count"]
    for m in modifications:
        name = MOD_ALIASES.get(m["name"], m["name"])
        actual = {d["element"]: d["count"] for d in m["element_deltas"] if d["count"]}
        known = MODIFICATIONS.get(name)
        unique=len({d["element"] for d in m["element_deltas"]})==len(m["element_deltas"])
        valid=known is not None and actual==known[0] and unique and 1<=m["count"] and total_counts[name]<=known[1]
        identity.append(dict(name=m["name"], status="unknown" if known is None else "pass" if valid else "fail",
            reason=f"核对名称、净变化、元素条目唯一性及合计次数；本次{name}合计{total_counts[name]}，登记上限{known[1] if known else '未知'}"))
    registered_plan=None if allowed_compositions is None else any(
        row["core_formula"]==core_formula and Counter({MOD_ALIASES.get(m["name"],m["name"]):m["count"] for m in row["modifications"]})==total_counts
        for row in allowed_compositions)
    generic=validate_core_definition(core_formula,validated_core_smiles,target_formula,core_subtype,family_id) if validated_core_smiles else dict(
        status="unknown",reason="未提供完整的母核分子式/SMILES；保留分析假设，不能进入结构交付")
    binding=dict(status="pass",reason="未改变S3已有母核定义；缺失的定义仍须由母核定义检查补齐")
    if inherited_core_formula and core_formula and formula_counts(inherited_core_formula)!=formula_counts(core_formula):
        binding=dict(status="fail",reason=f"S4不能替换S3母核分子式：上游={inherited_core_formula}，本提案={core_formula}")
    elif inherited_core_smiles and validated_core_smiles:
        inherited=validate_core_definition(inherited_core_formula or core_formula,inherited_core_smiles,
            target_formula,core_subtype,family_id)
        if generic["status"]=="fail" or (inherited["status"]==generic["status"]=="pass" and
                inherited["core_smiles"]!=generic["core_smiles"]):
            binding=dict(status="fail",reason="S4母核拓扑与S3定义冲突；沿用上游母核，不得借修饰步骤换母核")
    return dict(**composition, core_supported=core_formula in allowed_core_formulas or generic["status"]=="pass", modification_checks=identity,
                generic_core_definition=generic,parent_core_binding=binding,
                registered_plan=registered_plan,
                element_delta_note="computed_formula与target_formula不同是本提案错误，不构成整个骨架家族的反证")


def peak_assignment_audit(peaks, precursor_mz, computed_peak_ids, fragments, paths, assignments,
                          formula_candidate_id, allowed_rule_ids, strong_threshold_pct=3.0, formula_losses=(),loss_observations=(),
                          rule_sources=None,core_subtype=None,adduct=None,formulas=(),precursor_hypotheses=()):
    from .spectrum_evidence import fragment_mass_tier, spectrum_profile
    by_peak = defaultdict(list)
    fragment_map = {f["candidate_id"]: f for f in fragments}
    path_map = {p["path_id"]:p for p in paths}
    formula_loss_map = {f["candidate_id"]:f for f in formula_losses}
    formula_hypothesis=next((f.get("precursor_hypothesis_id") for f in formulas if f["candidate_id"]==formula_candidate_id),None)
    observation_map = {o["observation_id"]:o for o in loss_observations}
    peak_map = {p["peak_id"]:p for p in peaks}
    for a in assignments:
        by_peak[a["peak_id"]].append(a)
    known = {p["peak_id"] for p in peaks}
    errors = [f"unknown peak {pid}" for pid in by_peak if pid not in known]
    rows, unexplained = [], []
    for p in peaks:
        pid = p["peak_id"]
        strong = float(p["relative_intensity_pct"]) > strong_threshold_pct
        precursor = abs(float(p["mz"])-float(precursor_mz)) <= .005
        proposed = by_peak.get(pid, [])
        accepted = None
        accepted_fragment = None
        rule_checks=[]
        layers=dict(ion_formula="unknown",element_difference="unknown",rule_applicability="unknown",
                    mechanism="unknown",region="unknown",position="unknown")
        for a in proposed:
            f = fragment_map.get(a.get("fragment_candidate_id"))
            path = path_map.get(a.get("path_id"))
            numeric = bool(f and f["peak_id"]==pid and f["formula_candidate_id"]==formula_candidate_id
                and fragment_mass_tier(f)!="unverified"
                and f.get("charge")==(-1 if adduct and adduct.endswith("-") else 1))
            path_ok = a.get("path_id") is None or bool(path and pid in path["peak_ids"] and
                (not path.get("precursor_hypothesis_id") or path["precursor_hypothesis_id"]==formula_hypothesis) and
                (not path.get("formula_candidate_ids") or formula_candidate_id in path["formula_candidate_ids"]))
            loss=formula_loss_map.get(a.get("loss_candidate_id"))
            loss_ok=a.get("loss_candidate_id") is None or bool(loss and loss["to_fragment_id"]==a.get("fragment_candidate_id") and loss["formula_candidate_id"]==formula_candidate_id)
            observation=observation_map.get(a.get("loss_observation_id"))
            observation_ok=a.get("loss_observation_id") is None or bool(observation and observation["to_peak_id"]==pid and
                (formula_hypothesis is None or observation["precursor_hypothesis_id"]==formula_hypothesis))
            # A-ring/B-ring are anatomical labels, not negatively charged ions.
            # Only complete charged labels or bracketed ions count as polarity.
            marks=re.findall(r"(?:[AB]|\])([+\-⁻⁺−])(?![A-Za-z0-9_])",a.get("channel",""))
            opposite={"-","⁻","−"} if not f or f.get("charge",1)>0 else {"+","⁺"}
            polarity_ok=not any(mark in opposite for mark in marks)
            composition_only=a.get("explanation_basis")=="composition_relation"
            rules_ok = (bool(a.get("rule_refs")) or composition_only) and set(a.get("rule_refs",()))<=set(allowed_rule_ids)
            from .peak_evidence import composition_relation_check
            relation_ok,relation_reason=composition_relation_check(a,f,loss,fragment_map,observation_map,peak_map,formula_candidate_id,
                precursor_mz=precursor_mz,adduct=adduct,formulas=formulas,precursor_hypotheses=precursor_hypotheses)
            scope_ok=not composition_only or (a.get("region","unknown")=="unknown" and not a.get("rule_claims"))
            from .rule_checks import check_claims
            aligned=check_claims(a,f,rule_sources or {},core_subtype)
            alignment_ok=not any(t["status"]=="fail" for t in aligned)
            rule_checks.extend(aligned)
            layers.update(ion_formula="pass" if numeric else "fail",element_difference="pass" if relation_ok else "unknown",
                          rule_applicability="fail" if not alignment_ok else "pass" if any(t["status"]=="pass" for t in aligned) else "unknown")
            if composition_only:
                rule_checks.append(dict(check_id=pid+":composition-relation",target_id=pid,
                    status="pass" if relation_ok and scope_ok else "fail",reason=relation_reason if scope_ok else
                    "组成关系不能同时声称环来源或诊断条款；改用规则假设并核对适用性",evidence_refs=[]))
            if numeric and path_ok and rules_ok and loss_ok and observation_ok and polarity_ok and alignment_ok and scope_ok and (not composition_only or relation_ok):
                accepted = a
                accepted_fragment = f
                break
            reasons=[]
            if not numeric:reasons.append(f"fragment_candidate_id={a.get('fragment_candidate_id')}不属于本峰/{formula_candidate_id}或质量误差超标")
            if not rules_ok:reasons.append(f"rule_refs={a.get('rule_refs')}不是有效规则ID")
            if not path_ok:reasons.append(f"path_id={a.get('path_id')}不存在或不包含本峰/公式")
            if not loss_ok:reasons.append(f"loss_candidate_id={a.get('loss_candidate_id')}无效；请使用formula_loss_candidates中本峰的floss-开头candidate_id，库观测ID应填loss_observation_id")
            if not observation_ok:reasons.append(f"loss_observation_id={a.get('loss_observation_id')}不指向本峰")
            if not polarity_ok:reasons.append("通道明确标注的离子极性与碎片电荷相反，不能跨极性套用")
            if not alignment_ok:reasons.extend(t["reason"] for t in aligned if t["status"]=="fail")
            if composition_only and not relation_ok:reasons.append(relation_reason)
            if not scope_ok:reasons.append("composition_relation只支持组成差量；region须为unknown且不能附带诊断rule_claims")
            errors.append(f"{pid}: "+"；".join(reasons))
        status = "precursor" if precursor else ("composition_supported" if accepted.get("explanation_basis")=="composition_relation" else "proposed") if accepted else "unexplained" if pid in computed_peak_ids else "not_computed"
        if strong and not precursor and accepted is None:
            unexplained.append(pid)
        rows.append(dict(peak_id=pid, relative_intensity_pct=p["relative_intensity_pct"], is_strong=strong,
                         status=status, assignment=accepted,checks=rule_checks,evidence_layers=layers,
                         mass_match_tier=fragment_mass_tier(accepted_fragment),
                         fragment_ppm_abs=accepted_fragment["ppm_abs"] if accepted_fragment else None,
                         search_tolerance_ppm=accepted_fragment.get("search_tolerance_ppm",5) if accepted_fragment else None))
    return dict(rows=rows, unexplained_strong_peak_ids=unexplained, strong_threshold_pct=strong_threshold_pct,
                spectrum_profile=spectrum_profile(peaks,precursor_mz,strong_threshold_pct),
                missing_peak_applicability=dict(status="unverified",hard_veto_allowed=False,
                    reason="未建立检出限、输入峰表完整性和规则实验条件的可比性；未观察到诊断峰只保留证据缺口，不排除母核或结构"),
                invalid_assignments=errors, note="proposed为规则引用假设；composition_supported为已复核的前体/碎片组成关系；具备部分有效峰证据且组成/母核等必要检查通过时可生成待验证候选，未解释强峰仍保留为风险，不确认前体身份、机制、环来源或位点")
