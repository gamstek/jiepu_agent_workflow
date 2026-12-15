"""Bounded formula seeds from already injected neutral-formula rule tables.

This is a hypothesis search outside the standard mass-window enumeration.
Observed masses are never changed and failed precursor ppm remains failed.
"""
import hashlib
import json
import re


def _table_formulas(rules):
    from .calculations import formula_counts, format_formula
    found = {}
    for rule in rules:
        columns = []
        for line in rule["excerpt"].splitlines():
            if not line.strip().startswith("|"):
                columns = []
                continue
            cells = [s.strip().strip("`*") for s in line.strip().strip("|").split("|")]
            headers = [i for i, s in enumerate(cells) if
                ("分子式" in s or "molecular formula" in s.lower() or "neutral formula" in s.lower())
                and not any(t in s.lower() for t in ("离子", "碎片", "ion formula", "fragment"))]
            if headers:
                columns = headers
                continue
            for index in columns:
                if index >= len(cells): continue
                formula = cells[index]
                if not re.fullmatch(r"(?:[A-Z][a-z]?\d*)+", formula): continue
                try:
                    counts = formula_counts(formula)
                    if any(n <= 0 or n > 60 for n in counts.values()) or sum(counts.values()) > 150:
                        continue
                    formula = format_formula(counts)
                except ValueError:
                    continue
                row = found.setdefault(formula, dict(formula=formula, rule_refs=[], sources=[]))
                if rule["evidence_id"] not in row["rule_refs"]:
                    row["rule_refs"].append(rule["evidence_id"])
                    row["sources"].append(rule["source"])
    return list(found.values())


def formula_review_seeds(rules, precursor_hypotheses, peaks, existing_formulas,
                         max_candidates=6, max_evaluated=8, max_peaks=12):
    """Reuse exact-mass/ppm/fragment calculators, returning their actual output.

    Same rounded neutral mass is only a bounded seed-selection heuristic; it
    never grants a 5 ppm pass, identifies a scaffold, or rejects other formulas.
    """
    from .calculations import calc, formula_counts, fragment_formulas
    from .analysis_tools import formula_program_checks
    if not (1 <= max_candidates <= 8 and max_candidates <= max_evaluated <= 12 and 2 <= max_peaks <= 20):
        raise ValueError("formula seed budget outside bounded range")
    known = {(r["precursor_hypothesis_id"], r["formula"]) for r in existing_formulas}
    hypotheses = {h["hypothesis_id"]: h for h in precursor_hypotheses}
    possible = []
    for entry in _table_formulas(rules):
        mass = json.loads(calc.calc_exact_mass(formula=entry["formula"]))
        exact = float(calc._cf.calc_exact_mass(formula_counts(entry["formula"])))
        for h in precursor_hypotheses:
            if h["adduct"] not in ("[M+H]+", "[M-H]-"):
                continue  # Fragment constraints below assume proton gain/loss.
            if (h["hypothesis_id"], entry["formula"]) in known:
                continue
            if int(exact + .5) != int(float(h["neutral_mass"]) + .5):
                continue
            possible.append(dict(**entry, precursor_hypothesis_id=h["hypothesis_id"],
                exact_mass=mass["exact_mass"], dbe=mass["dbe"],
                neutral_mass_distance_da=abs(exact - float(h["neutral_mass"]))))
    possible.sort(key=lambda r: (r["neutral_mass_distance_da"], r["formula"], r["precursor_hypothesis_id"]))
    evaluated = possible[:max_evaluated]
    strong = [p for p in peaks if float(p["relative_intensity_pct"]) > 3]
    strong.sort(key=lambda p: (-float(p["relative_intensity_pct"]), p["peak_id"]))
    fragments_by_hypothesis = {}
    selected_by_hypothesis = {}
    for hid, h in hypotheses.items():
        parents = [r["formula"] for r in evaluated if r["precursor_hypothesis_id"] == hid]
        covered = set(h.get("computed_peak_ids", ()))
        selected = [p for p in strong if p["peak_id"] in covered and float(p["mz"]) < float(h["mz"]) - .01][:max_peaks]
        selected_by_hypothesis[hid] = selected
        fragments_by_hypothesis[hid] = fragment_formulas(
            peaks=[(p["peak_id"], float(p["mz"])) for p in selected], parents=parents,
            charge=-1 if h["adduct"].endswith("-") else 1, ppm_tol=20.0)["rows"] if parents and selected else []
    rows = []
    for r in evaluated:
        h = hypotheses[r["precursor_hypothesis_id"]]
        ppm = json.loads(calc.calc_ppm(measured_mz=float(h["mz"]), formula=r["formula"], adduct=h["adduct"]))
        cid = "seed-" + hashlib.sha256((h["hypothesis_id"]+":"+r["formula"]).encode()).hexdigest()[:12]
        checks = formula_program_checks([dict(candidate_id=cid, formula=r["formula"], dbe=r["dbe"], ppm_abs=ppm["ppm"])],
            adduct=h["adduct"], observed_status="missing_input")["candidates"][0]["checks"]
        chemistry_ok = not any(t["status"] == "fail" and t["name"] != "precursor_ppm" for t in checks)
        fragments = [f for f in fragments_by_hypothesis[h["hypothesis_id"]] if f["parent_formula"] == r["formula"]]
        matched = {f["peak_id"] for f in fragments}
        strict = sorted({f["peak_id"] for f in fragments if f["mass_match_tier"] == "strict"})
        expanded = sorted({f["peak_id"] for f in fragments if f["mass_match_tier"] == "expanded"})
        selected = selected_by_hypothesis[h["hypothesis_id"]]
        searched = [p["peak_id"] for p in selected]
        verified = [p["peak_id"] for p in selected if p["peak_id"] in matched]
        mass_conflict = float(ppm["ppm"]) > 5
        rows.append(dict(**r, seed_id=cid, conditioned_precursor_mz=h["mz"], adduct=h["adduct"],
            theoretical_precursor_mz=ppm["theoretical_mz"], ppm_abs=ppm["ppm"], mass_conflict=mass_conflict,
            window="extended" if mass_conflict else "standard",
            program_checks=checks, chemistry_checks_pass=chemistry_ok,
            verified_support_peak_ids=verified, matched_strong_peak_count=len(verified),
            matched_strong_intensity_pct=sum(float(p["relative_intensity_pct"]) for p in selected if p["peak_id"] in matched),
            strict_support_peak_ids=strict, expanded_support_peak_ids=expanded,
            searched_no_match_peak_ids=[p for p in searched if p not in matched],
            not_computed_strong_peak_ids=[p["peak_id"] for p in strong if p["peak_id"] not in set(searched)],
            fragment_matches=fragments, evaluated_peak_ids=searched,
            # A single strict peak only screens; inclusion also needs a second
            # independently verified peak and the rule-table origin.
            eligible_for_proposal=chemistry_ok and len(strict) >= 1 and len(verified) >= 2,
            status="conditional_formula_hypothesis_only"))
    rows.sort(key=lambda r: (not r["eligible_for_proposal"], -r["matched_strong_peak_count"],
                            -r["matched_strong_intensity_pct"], r["neutral_mass_distance_da"], r["seed_id"]))
    return dict(status="available" if rows else "no_seed", candidates=rows[:max_candidates],
        evaluated_candidates=rows,
        deferred_candidates=[dict(formula=r["formula"],precursor_hypothesis_id=r["precursor_hypothesis_id"],
            rule_refs=r["rule_refs"],reason="达到规则种子预核算预算，尚未计算；不作化学排除") for r in possible[max_evaluated:]],
        evaluated_count=len(rows), omitted_by_evaluation_budget=max(0,len(possible)-len(evaluated)),
        omitted_by_display_budget=max(0,len(rows)-max_candidates),
        budgets=dict(max_candidates=max_candidates,max_evaluated=max_evaluated,max_peaks=max_peaks),
        seed_mass_filter="same_rounded_neutral_mass; hypothesis_search_only",
        scope="仅从当前已加载规则的中性分子式表提取种子，按原前体解释计算真实ppm及20ppm碎片搜索，逐项区分≤5ppm严格命中和扩展命中；不读取标签或记忆，不改质量，不放宽前体5ppm门槛，不确认母核/机理/位置。表外假设仍可由模型提出。")
