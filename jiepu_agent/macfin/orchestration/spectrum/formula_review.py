"""One bounded, evidence-led formula review; input masses remain immutable."""
from decimal import Decimal

from ..scaffold.legacy_scaffold_table import recorded_request_payload
from ..core.schemas import (FactCard, FactsResult, FormulaCandidate, FragmentFormulaCandidate,
    FragmentComputation, PredictedIsotopes, IsotopePeak, FormulaLossCandidate,
    FormulaLossSearch, BasicPeakRelationships, Stage, FormulaReviewTrigger)


def scaffold_formula_supplement_needed(screen, active_formula_ids, strict_support,
        rules_present, no_usable, repair, review_count, max_reviews):
    """Program gate for the extra-formula precheck after S3 exhausts.

    The element-feasibility arm reads only ``scaffold_screen.rows`` (an empty
    list means no registered core fits the target formula's elements); it does
    not use template_coverage status or model reasoning. Neither arm is a
    chemical rejection: they only decide whether a bounded precheck is useful.
    """
    if not (no_usable and not repair and rules_present and review_count < max_reviews):
        return False
    active = tuple(active_formula_ids)
    if not active:
        return True
    feasible = {row["formula_candidate_id"] for row in screen.get("rows", ())}
    no_element_feasible_core = not any(fid in feasible for fid in active)
    strict_thin = all(len(strict_support.get(fid, ())) < 2 for fid in active)
    return no_element_feasible_core or strict_thin


def modification_formula_supplement_needed(*, usable_modification, can_retry, review_count,
        max_reviews, rules_present, model_proposals):
    """Program gate for the extended-window precheck after S4 exhausts.

    This only covers "no usable modification, no model formula proposal".
    It never marks the S4 result as passed; the single review budget and the
    seed admission (strict plus second independent support) still apply.
    """
    return bool(not usable_modification and not can_retry and review_count < max_reviews
        and rules_present and not model_proposals)


def checked_proposals(card, registry, proposals):
    """Shared validation for optional upstream and mandatory S2 proposals."""
    from .calculations import formula_counts, format_formula
    evidence = {e.evidence_id: e.kind for e in card.evidence + tuple(registry)}
    strong = {p.peak_id for p in card.spectrum.peaks if p.relative_intensity_pct > 3}
    hypotheses = {h.hypothesis_id for h in card.precursor_hypotheses}
    known = {(f.precursor_hypothesis_id, format_formula(formula_counts(f.formula))) for f in card.formula_candidates}
    accepted = []
    for p in proposals:
        try:
            counts = formula_counts(p.formula)
            formula = format_formula(counts)
        except ValueError:
            continue
        key = (p.precursor_hypothesis_id, formula)
        if (key in known or p.precursor_hypothesis_id not in hypotheses
                or not 0 < sum(counts.values()) <= 150 or any(n <= 0 or n > 60 for n in counts.values())
                or len(set(p.support_peak_ids)) < 2 or not set(p.support_peak_ids) <= strong
                or not all(e in evidence for e in p.evidence_refs)
                or not any(evidence.get(e) == "tool" for e in p.evidence_refs)
                or not all(evidence.get(e) == "rule" for e in p.rule_refs)):
            continue
        accepted.append(p.model_copy(update={"formula": formula}))
        known.add(key)
    return tuple(accepted[:3])


def review_proposals(state, result):
    from ..core.routing import usable_modification, usable_scaffold
    if (state.current_stage not in (Stage.SCAFFOLD, Stage.MODIFICATION) or result is None
            or state.formula_review_count >= state.policy.max_formula_reviews):
        return ()
    card = state.facts_result.fact_card
    active = set(state.formula_assessment.active_formula_ids)
    base = max(card.spectrum.peaks, key=lambda p: p.raw_intensity).peak_id
    base_supported = any(f.peak_id == base and f.formula_candidate_id in active for f in card.fragment_formula_candidates)
    usable = any(usable_scaffold(c, state.excluded_family_ids) for c in result.candidates) if state.current_stage == Stage.SCAFFOLD else any(
        usable_modification(c) for c in result.candidates)
    if usable and base_supported:
        return ()
    return checked_proposals(card, state.evidence_registry, getattr(result, "formula_proposals", ()))


def program_review_trigger(state, result):
    """Trigger from computed conflicts, not a phrase in model reasoning.

    Missing calculations/rules, schema failures and wrongly specified unit
    deltas alone are not formula contradictions.
    """
    if (state.current_stage not in (Stage.SCAFFOLD, Stage.MODIFICATION) or result is None
            or state.formula_review_count >= state.policy.max_formula_reviews or not state.formula_assessment):
        return None
    card = state.facts_result.fact_card
    active = set(state.formula_assessment.active_formula_ids)
    if not active: return None
    matched = {(f.formula_candidate_id, f.peak_id) for f in card.fragment_formula_candidates}
    computed = {(r.formula_candidate_id, r.peak_id): r for r in card.fragment_computations if r.status.value in ("available", "no_match")}
    strong = sorted((p for p in card.spectrum.peaks if p.relative_intensity_pct > 3), key=lambda p: -p.raw_intensity)
    base = max(card.spectrum.peaks, key=lambda p: p.raw_intensity)
    unsupported = [p.peak_id for p in strong if all((fid, p.peak_id) in computed and
                    (fid, p.peak_id) not in matched for fid in active)]
    codes, refs = [], set()
    if base.peak_id in unsupported and len(unsupported) >= 2:
        codes.append("computed_base_and_strong_peaks_unmatched")
        refs.update(e for pid in unsupported for fid in active for e in computed[(fid, pid)].evidence_refs)
    if state.current_stage == Stage.MODIFICATION and result.candidates and state.scaffold_assessment:
        scaffolds = {c.candidate_id: c for c in state.scaffold_assessment.candidates}
        def consistent_units_but_unbalanced(candidate):
            sc = scaffolds.get(candidate.scaffold_candidate_id)
            checks = {c.check_id.rsplit(":", 1)[-1]: c for c in candidate.consistency_checks}
            required = {"core_definition": "pass", "modification_identity": "pass", "balance": "fail"}
            return (sc is not None and not sc.composition_options and all(
                name in checks and checks[name].status.value == status and checks[name].evidence_refs for name, status in required.items())
                and not any(c.status.value == "fail" and c.check_id.rsplit(":", 1)[-1] in
                            ("parent_core_binding", "generic_core_definition") for c in candidate.consistency_checks))
        # A correct composition already available on another retained branch
        # means the local failed proposal should be repaired instead.
        if not any(c.composition_options for c in scaffolds.values()) and all(consistent_units_but_unbalanced(c) for c in result.candidates):
            codes.append("all_checked_modification_compositions_unbalanced")
            refs.update(e for c in result.candidates for t in c.consistency_checks if t.check_id.endswith(":balance") for e in t.evidence_refs)
    if not codes or not refs: return None
    return FormulaReviewTrigger(source_stage=state.current_stage, source_attempt_id=state.current_attempt_id,
        reason_codes=tuple(codes), active_formula_ids=tuple(state.formula_assessment.active_formula_ids),
        unsupported_peak_ids=tuple(unsupported), evidence_refs=tuple(sorted(refs)))


def review_packet(state, records):
    """Small proposal-only context; reuse actual upstream rules, no memories."""
    from ..llm.rule_context import complete_sections
    from ..llm.shared_context import fragment_support_summary
    card = state.facts_result.fact_card
    active = set(state.formula_review_trigger.active_formula_ids)
    support = {row["formula_candidate_id"]: row for row in fragment_support_summary(card)}
    peak_fields = ("strong_matched_peak_ids", "strict_strong_matched_peak_ids", "expanded_strong_matched_peak_ids")
    registry = {e.evidence_id: e for e in card.evidence + state.evidence_registry}
    rules, seen, remaining = [], set(), 12000
    candidates = []
    for record in reversed(records):
        if record.get("stage") not in ("S3", "S4"): continue
        for rule in recorded_request_payload(record).get("rules", ()):
            e = registry.get(rule["evidence_id"])
            if e and e.kind == "rule" and e.reference.startswith("skills/") and rule["source"] == e.reference and e.evidence_id not in seen:
                candidates.append(rule); seen.add(e.evidence_id)
    # Composition tables first; do not introduce any previously unread skill.
    candidates.sort(key=lambda r: ("screening-table" not in r["source"], "composition" not in r["source"]))
    for rule in candidates:
        if len(rules) >= 4 or remaining < 200: break
        excerpt, _, _ = complete_sections(rule["excerpt"], ("formula", "分子式", "methoxy", "组成"), min(4000, remaining))
        if excerpt:
            rules.append({**rule, "excerpt": excerpt}); remaining -= len(excerpt)
    formulas = [dict(candidate_id=f.candidate_id, formula=f.formula, precursor_hypothesis_id=f.precursor_hypothesis_id,
        ppm_abs=str(f.ppm_abs), dbe=str(f.dbe), evidence_refs=f.evidence_refs,
        **{field: support[f.candidate_id][field] for field in peak_fields})
        for f in card.formula_candidates if f.candidate_id in active]
    allowed = set(state.formula_review_trigger.evidence_refs)
    allowed.update(e for f in formulas for e in f["evidence_refs"])
    allowed.update(e for h in card.precursor_hypotheses for e in h.evidence_refs)
    allowed.update(r["evidence_id"] for r in rules)
    return dict(task="formula_review", formula_review_round=state.formula_review_count,
        trigger=state.formula_review_trigger.model_dump(mode="json"),
        raw_input=dict(mass=str(card.spectrum.precursor_mz), mass_field=card.spectrum.mass_field,
            mass_convention=card.spectrum.mass_convention, adduct=card.spectrum.declared_adduct),
        precursor_hypotheses=[h.model_dump(mode="json") for h in card.precursor_hypotheses],
        peaks=[dict(peak_id=p.peak_id, mz=str(p.mz), relative_intensity_pct=str(p.relative_intensity_pct)) for p in card.spectrum.peaks],
        existing_formulas=formulas, all_existing_formula_pairs=[dict(formula=f.formula, precursor_hypothesis_id=f.precursor_hypothesis_id) for f in card.formula_candidates],
        upstream_formula_proposals=[p.model_dump(mode="json") for p in state.formula_review_request],
        rules=rules, allowed_evidence_ids=sorted(allowed),
        instructions="只提出最多3个额外中性分子式；强峰/实际规则和工具引用必填。无依据可返回空列表并解释原因。不能自动改质量、抄历史答案或给新假设虚构ppm。")


def add_seed_evidence(state, runner, payload):
    """Run fixed prechecks and add real outputs, rather than bare call IDs."""
    data, ev = runner.call("formula_review_seeds", rules=payload["rules"],
        precursor_hypotheses=payload["precursor_hypotheses"], peaks=payload["peaks"],
        existing_formulas=payload["all_existing_formula_pairs"])
    rows = []
    for seed in data["candidates"]:
        fragments = []
        for pid in seed["verified_support_peak_ids"][:6]:
            matches = [f for f in seed["fragment_matches"] if f["peak_id"] == pid]
            if matches:
                match = min(matches, key=lambda f: f["ppm_abs"])
                fragments.append({k: match[k] for k in ("peak_id","ion_formula","theoretical_mz","ppm_abs","mass_match_tier","charge")})
        rows.append(dict(seed_id=seed["seed_id"],formula=seed["formula"],precursor_hypothesis_id=seed["precursor_hypothesis_id"],
            exact_mass=seed["exact_mass"],dbe=seed["dbe"],conditioned_precursor_mz=seed["conditioned_precursor_mz"],
            theoretical_precursor_mz=seed["theoretical_precursor_mz"],ppm_abs=seed["ppm_abs"],mass_conflict=seed["mass_conflict"],
            window=seed.get("window","standard"),eligible_for_proposal=seed["eligible_for_proposal"],
            verified_support_peak_ids=seed["verified_support_peak_ids"][:6],
            strict_support_peak_ids=seed.get("strict_support_peak_ids",[])[:6],
            expanded_support_peak_ids=seed.get("expanded_support_peak_ids",[])[:6],
            searched_no_match_peak_ids=seed.get("searched_no_match_peak_ids",[])[:6],
            not_computed_strong_peak_ids=seed.get("not_computed_strong_peak_ids",[])[:6],
            matched_strong_peak_count=seed["matched_strong_peak_count"],fragment_matches=fragments,
            checks=[dict(name=t["name"],status=t["status"]) for t in seed["program_checks"]],
            evidence_refs=[ev.evidence_id],rule_refs=seed["rule_refs"],scope="质量冲突仍保留，仅为复核假设，不是结构确证"))
    payload["computed_formula_seeds"] = dict(status=data["status"],candidates=rows,evidence_refs=[ev.evidence_id],
        budgets=data["budgets"],scope=data["scope"],full_output_reference="tool_calls.json#"+ev.evidence_id)
    requested=set(state.formula_review_trigger.unsupported_peak_ids)
    tool_evidence=[]
    for record in runner.records:
        if record["call_id"] not in state.formula_review_trigger.evidence_refs or record.get("status")!="success":continue
        output=record.get("output",{})
        if record["tool"]=="fragment_formulas":
            args=record["arguments"]
            queried={p[0] for p in args["peaks"]}
            actual=output.get("rows",[])
            tool_evidence.append(dict(evidence_id=record["call_id"],tool=record["tool"],
                ppm_tolerance=args.get("ppm_tol",5.0),parent_formulas=args["parents"],
                peak_results=[dict(peak_id=pid,status="not_run" if pid not in queried else
                    "matched" if any(r["peak_id"]==pid for r in actual) else "no_match",
                    matches=[{k:r[k] for k in ("parent_formula","ion_formula","theoretical_mz","ppm_abs","mass_match_tier")}
                             for r in actual if r["peak_id"]==pid][:3]) for pid in sorted(requested)]))
    payload["trigger_tool_evidence"] = tool_evidence
    payload["allowed_evidence_ids"] = sorted(set(payload["allowed_evidence_ids"]) | {ev.evidence_id})
    payload["instructions"] += ("computed_formula_seeds是实际工具输出；eligible_for_proposal只表示可提交待复核假设。"
        "前体匹配等级与碎片匹配等级分开记录：碎片统一按20ppm搜索，按每条实际绝对误差分为strict/expanded/"
        "范围内无匹配/未计算；前体是扩展窗口不使实际strict的碎片降级，也不把三种状态统称为未匹配。"
        "优先比较这些种子，复制其真实evidence_refs、rule_refs和至少两个verified_support_peak_ids到提案；seed_id不是输出字段。"
        "质量冲突不禁止提出条件假设，不能将其说成质量通过；没有唯一确证不是拒绝所有可核算假设的充分理由。"
        "不保留有数值支持的种子时说明具体反对证据；仍允许提出表外、有实际依据的新假设。")
    return ev,data


def build_review_pool(state, upstream, model_proposals, seed_data, seed_ev, registry, model_payload, limit=3):
    """Compare all sources before spending the bounded admission budget.

    Rule seeds with verified support are legitimate *formula hypotheses* even
    if the proposal model returns an empty answer. S2 still owns selection.
    """
    from .calculations import formula_counts,format_formula
    from ..core.schemas import FormulaProposal
    if not 1<=limit<=3:raise ValueError("formal formula-review admission budget must be 1 to 3")
    card=state.facts_result.fact_card
    known={e.evidence_id:e.kind for e in card.evidence+tuple(registry)}
    records={}; choices={}
    def add(proposal,source,rank,seed=None):
        try:formula=format_formula(formula_counts(proposal.formula))
        except ValueError:formula=proposal.formula
        key=(proposal.precursor_hypothesis_id,formula)
        row=records.setdefault(key,dict(formula=formula,precursor_hypothesis_id=key[0],sources=[],status="pending",
            reason="等待统一复核核算",prechecked=False,admission_attempted=False,
            claimed_support_peak_ids=[],verified_support_peak_ids=[],evidence_refs=[],rule_refs=[]))
        if source not in row["sources"]:row["sources"].append(source)
        row["claimed_support_peak_ids"]=list(dict.fromkeys((*row["claimed_support_peak_ids"],*proposal.support_peak_ids)))
        row["evidence_refs"]=list(dict.fromkeys((*row["evidence_refs"],*(e for e in proposal.evidence_refs if e in known))))
        row["rule_refs"]=list(dict.fromkeys((*row["rule_refs"],*(e for e in proposal.rule_refs if known.get(e)=="rule"))))
        if seed:
            row.update(prechecked=True,verified_support_peak_ids=seed["verified_support_peak_ids"],
                strict_support_peak_ids=seed.get("strict_support_peak_ids",[]),
                expanded_support_peak_ids=seed.get("expanded_support_peak_ids",[]),
                mass_conflict=seed["mass_conflict"],window=seed.get("window","standard"))
        allowed=True
        if source=="model_review":
            allowed=set(proposal.evidence_refs)<=set(model_payload["allowed_evidence_ids"]) and set(proposal.rule_refs)<={r["evidence_id"] for r in model_payload["rules"]}
        accepted=checked_proposals(card,registry,(proposal,)) if allowed else ()
        if not accepted:
            if key not in choices:row.update(status="proposal_invalid",reason="提案未满足新组成、前体绑定、强峰ID或实际引用条件；未执行正式纳入核算")
            return
        if key not in choices or rank<choices[key][0]:choices[key]=(rank,accepted[0])
        row.update(status="pending",reason="已进入统一候选池，等待预算内正式纳入核算")

    for seed in seed_data.get("evaluated_candidates",seed_data.get("candidates",())):
        key=(seed["precursor_hypothesis_id"],seed["formula"])
        if not seed["eligible_for_proposal"]:
            records[key]=dict(formula=key[1],precursor_hypothesis_id=key[0],sources=["rule_seed"],status="precheck_insufficient",
                reason="规则种子已预核算，未满足适用组成约束或两条强峰支持；不作普遍化学排除",prechecked=True,
                admission_attempted=False,verified_support_peak_ids=seed["verified_support_peak_ids"],mass_conflict=seed["mass_conflict"],
                claimed_support_peak_ids=[],evidence_refs=[seed_ev.evidence_id],rule_refs=seed["rule_refs"])
            continue
        p=FormulaProposal(formula=seed["formula"],precursor_hypothesis_id=seed["precursor_hypothesis_id"],
            reason="已加载规则表种子经程序预核算，具备组成及强峰支持，作为条件假设交S2比较；不代表前体质量通过或结构确证",
            support_peak_ids=tuple(seed["verified_support_peak_ids"][:6]),evidence_refs=(seed_ev.evidence_id,),rule_refs=tuple(seed["rule_refs"]))
        add(p,"rule_seed",(0,-seed["matched_strong_peak_count"],-seed["matched_strong_intensity_pct"],seed["neutral_mass_distance_da"]),seed)
    for i,p in enumerate(upstream):add(p,"upstream_proposal",(2,0,0,i))
    for i,p in enumerate(model_proposals):add(p,"model_review",(1,0,0,i))
    for seed in seed_data.get("deferred_candidates",()):
        key=(seed["precursor_hypothesis_id"],seed["formula"])
        records.setdefault(key,dict(formula=key[1],precursor_hypothesis_id=key[0],sources=["rule_seed"],status="budget_deferred",
            reason=seed["reason"],prechecked=False,admission_attempted=False,evidence_refs=(seed_ev.evidence_id,),rule_refs=seed["rule_refs"]))
    ordered=sorted(choices,key=lambda key:(choices[key][0],key))
    for key in ordered[limit:]:
        records[key].update(status="budget_deferred",reason="达到正式纳入核算预算，未执行此项；预核算状态单列，不作化学排除")
    selected=tuple(choices[key][1] for key in ordered[:limit])
    return selected,list(records.values())


def supplement_formulas(state, runner, *, review_records=None):
    """Append calculations under the ORIGINAL precursor hypotheses, never a
    theoretical mass supplied as measured_mz. All requests, including rejected
    ones, remain recorded in state/history and tool outputs.
    """
    from .calculations import formula_counts, format_formula
    card = state.facts_result.fact_card
    def record(proposal,status,reason,**fields):
        if review_records is None:return
        item=next((r for r in review_records if r["formula"]==proposal.formula and r["precursor_hypothesis_id"]==proposal.precursor_hypothesis_id),None)
        if item is not None:
            refs=fields.pop("evidence_refs",())
            if "verified_support_peak_ids" in fields:
                fields.setdefault("unmatched_support_peak_ids",sorted(set(item.get("claimed_support_peak_ids",()))-set(fields["verified_support_peak_ids"])))
            item.update(status=status,reason=reason,admission_attempted=True,**fields)
            item["evidence_refs"]=list(dict.fromkeys((*item.get("evidence_refs",()),*refs)))
    added_formulas, fragments, computations, patterns, additions = [], [], [], [], []
    for index, p in enumerate(state.formula_review_request, 1):
        prior=next((f for f in card.formula_candidates if f.origin=="fragment_hypothesis" and f.formula==p.formula and
                    f.precursor_hypothesis_id==p.precursor_hypothesis_id),None)
        if prior:
            record(p,"admitted","复用已追加事实卡的计算候选，不重复计算",fact_card_candidate_id=prior.candidate_id,
                mass_conflict=prior.mass_conflict,evidence_refs=prior.evidence_refs)
            continue
        h = next(h for h in card.precursor_hypotheses if h.hypothesis_id == p.precursor_hypothesis_id)
        cid = f"review{state.formula_review_count}-f{index}"
        refs=[]
        try:
            mass, ev = runner.call("calc_exact_mass", formula=p.formula)
            refs.append(ev.evidence_id);additions.append(ev)
            ppm, ppm_ev = runner.call("calc_ppm", measured_mz=float(h.mz), formula=p.formula, adduct=h.adduct)
            refs.append(ppm_ev.evidence_id);additions.append(ppm_ev)
            selected = [q for q in card.spectrum.peaks if q.peak_id in h.computed_peak_ids and q.mz < h.mz - Decimal("0.01")]
            result, frag_ev = runner.call("fragment_formulas", peaks=[(q.peak_id, float(q.mz)) for q in selected],
                parents=[p.formula], charge=-1 if h.adduct.endswith("-") else 1, ppm_tol=20.0)
            refs.append(frag_ev.evidence_id);additions.append(frag_ev)
        except (ValueError,KeyError,TypeError) as exc:
            record(p,"tool_error","本提案核算出错，继续核算候选池其余项；"+type(exc).__name__+":"+str(exc)[:300],evidence_refs=refs)
            continue
        neutral_ppm = abs(h.neutral_mass - Decimal(str(mass["exact_mass"]))) / Decimal(str(mass["exact_mass"])) * 1000000
        fs = [FragmentFormulaCandidate(candidate_id=f"{cid}-ff{i}", formula_candidate_id=cid,
            **{k: v for k, v in row.items() if k != "parent_formula"}, evidence_refs=(frag_ev.evidence_id,))
            for i, row in enumerate(result["rows"], 1)]
        supported = {f.peak_id for f in fs}
        # An unsupported proposal never enters the fact-card candidate set.
        if not set(p.support_peak_ids) <= supported:
            record(p,"not_admitted","本提案所声明的支持峰未全部通过20ppm碎片式搜索，继续检查其他候选；5ppm严格/扩展命中分层记录，不作家族否决",
                unmatched_support_peak_ids=sorted(set(p.support_peak_ids)-supported),
                verified_support_peak_ids=sorted(supported & {q.peak_id for q in card.spectrum.peaks if q.relative_intensity_pct>3}),
                mass_conflict=float(ppm["ppm"])>5,evidence_refs=refs)
            continue
        f = FormulaCandidate(candidate_id=cid, precursor_hypothesis_id=h.hypothesis_id, formula=format_formula(formula_counts(p.formula)),
            exact_mass=mass["exact_mass"], dbe=mass["dbe"], ppm_abs=ppm["ppm"], neutral_ppm_abs=neutral_ppm,
            theoretical_precursor_mz=ppm["theoretical_mz"], origin="fragment_hypothesis",
            mass_conflict=float(ppm["ppm"]) > 5,
            window="extended" if float(ppm["ppm"]) > 5 else "standard",
            support_peak_ids=p.support_peak_ids, proposal_reason=p.reason,
            evidence_refs=(ev.evidence_id, ppm_ev.evidence_id, frag_ev.evidence_id))
        added_formulas.append(f); fragments.extend(fs)
        record(p,"admitted","已追加事实卡，等待S2适用约束检查及选择；质量冲突仍保留",
            fact_card_candidate_id=cid,verified_support_peak_ids=sorted(supported & {q.peak_id for q in card.spectrum.peaks if q.relative_intensity_pct>3}),
            mass_conflict=f.mass_conflict,evidence_refs=refs)
        selected_ids = {q.peak_id for q in selected}
        computations.extend(FragmentComputation(peak_id=q.peak_id, formula_candidate_id=cid,
            status="available" if q.peak_id in supported else "no_match" if q.peak_id in selected_ids else "not_run",
            candidate_ids=tuple(v.candidate_id for v in fs if v.peak_id == q.peak_id),
            reason="补充分子式的独立碎片式计算；不修改前体质量", evidence_refs=(frag_ev.evidence_id,) if q.peak_id in selected_ids else ())
            for q in card.spectrum.peaks)
        isotopes, iso_ev = runner.call("calc_isotope_pattern", formula=p.formula, top=3)
        additions.append(iso_ev)
        patterns.append(PredictedIsotopes(formula_candidate_id=cid, evidence_refs=(iso_ev.evidence_id,),
            peaks=tuple(IsotopePeak(offset_da=m, relative_abundance_pct=Decimal(str(a))*100) for m, a in isotopes["peaks"])))
    if not added_formulas:
        return state.facts_result
    data, loss_ev = runner.call("formula_loss_candidates", formulas=[f.model_dump(mode="json") for f in added_formulas],
        fragments=[f.model_dump(mode="json") for f in fragments], losses=[n.model_dump(mode="json") for n in card.neutral_losses],
        adduct=card.spectrum.declared_adduct)
    additions.append(loss_ev)
    derived = tuple(FormulaLossCandidate(**row, evidence_refs=(loss_ev.evidence_id,)) for row in data["rows"])
    all_derived = card.formula_loss_candidates + derived
    basic, graph_ev = runner.call("basic_peak_relationships", losses=[n.model_dump(mode="json") for n in card.neutral_losses],
        formula_losses=[f.model_dump(mode="json") for f in all_derived])
    additions.append(graph_ev)

    def search_update(search, count):
        if not search or not count: return search
        # Enumeration settings/results are recoverable by subtracting the
        # explicit supplemented_count; originals also remain in the S1 attempt.
        return type(search).model_validate({**search.model_dump(), "supplemented_count": search.supplemented_count+count,
            "retained_count": search.retained_count+count, "total_found": search.total_found+count,
            "max_retained": search.max_retained+count,
            "evidence_refs": tuple(dict.fromkeys(search.evidence_refs + tuple(e.evidence_id for e in additions))),
            "omitted": [o.model_copy(update={"rank": o.rank+count}) for o in search.omitted]})

    updated = FactCard.model_validate({**card.model_dump(), "schema_version": "0.4",
        "evidence": card.evidence + tuple(additions), "formula_candidates": card.formula_candidates + tuple(added_formulas),
        "fragment_formula_candidates": card.fragment_formula_candidates + tuple(fragments),
        "fragment_computations": card.fragment_computations + tuple(computations),
        "isotope_predicted": card.isotope_predicted + tuple(patterns), "formula_loss_candidates": all_derived,
        "formula_loss_search": FormulaLossSearch(status="available" if all_derived else "no_match",
            reason="原始观测质量下的组成差量；补充假设质量冲突不被豁免",
            evidence_refs=tuple(dict.fromkeys((*card.formula_loss_search.evidence_refs, loss_ev.evidence_id)))),
        "basic_peak_relationships": BasicPeakRelationships(**basic, evidence_refs=(graph_ev.evidence_id,)),
        "formula_search": search_update(card.formula_search, len(added_formulas)),
        "formula_searches": tuple(search_update(s, sum(f.precursor_hypothesis_id == s.precursor_hypothesis_id for f in added_formulas))
                                  for s in card.formula_searches)})
    return FactsResult(**{**state.facts_result.model_dump(), "fact_card": updated})
