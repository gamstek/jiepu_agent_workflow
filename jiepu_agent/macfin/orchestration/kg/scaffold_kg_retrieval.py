"""Retrieve conditional background from the scoped KG, without creating evidence IDs."""
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from ..scaffold.scaffold_evidence_plan import TEMPLATE_RULE_SUBTYPES
from . import scaffold_kg_dispatch as dispatch
from .scaffold_kg_store import open_scaffold_kg


_ROOT = Path(__file__).resolve().parents[3]
_SCOPE = (
    "按分支比较候选并核对条件与反例。verified_cells 仅核对离子式及电荷或直接丢失组成。"
    "原文与匹配词不可用于峰归属、排除、确证或证据引用。条件未知保留待核验。"
)


def _branches(payload, plan, composition, card):
    branches = defaultdict(lambda: dict(subtypes=set(), ions=set(), losses=set()))
    active = {(f["candidate_id"], f["precursor_hypothesis_id"]): f for f in payload["formula_candidates"]}
    for row in plan["candidates"]:
        key = row["formula_candidate_id"], row["precursor_hypothesis_id"]
        if (key in active and key[1] and row["status"] != "hard_conflict"
                and row["family_id"] not in payload.get("excluded_families", ())
                and (not payload.get("allowed_backtrack_families")
                     or row["family_id"] in payload["allowed_backtrack_families"])):
            branches[key].update(formula=active[key]["formula"], mz=active[key].get("theoretical_precursor_mz"))
            branches[key]["subtypes"].add(row["subtype"])
    for row in payload.get("scaffold_screen", {}).get("rows", ()):
        key = row["formula_candidate_id"], row.get("precursor_hypothesis_id")
        if key[0] in {k[0] for k in active} and key[1] is None:
            key = key[0], next(k[1] for k in active if k[0] == key[0])
        if key in branches and row["subtype"] in branches[key]["subtypes"]:
            branches[key].setdefault("modifications", set()).update(
                m["name"] for opt in row.get("composition_options", ()) for m in opt.get("modifications", ()))
    dispatch.index_signals(branches, card, composition)
    return branches


def _match(branches, data):
    matches = []
    formulas = set(data["formulas"])
    for (fid, hid), branch in sorted(branches.items()):
        if data["targets"] and branch["formula"] not in data["targets"]:
            continue
        if data["mz"] and (not branch["mz"] or abs(float(branch["mz"]) - float(data["mz"])) > 0.01):
            continue
        ions, losses = formulas & branch["ions"], formulas & branch["losses"]
        types = sorted(branch["subtypes"].intersection(data["subtypes"]))
        hits = dispatch.exact_terms(branch, data["terms"])
        if data["targets"] or hits or ions or losses or (types and data["limit"]):
            matches.append(dict(formula_candidate_id=fid, precursor_hypothesis_id=hid,
                                **({"precursor_formula": branch["formula"]} if data["targets"] else {}),
                                **({"verified_cells": hits} if hits else {}),
                                ion_terms=sorted(ions), loss_terms=sorted(losses), subtypes=types))
    return matches


def _polarity(adduct):
    if adduct == "[M]+":
        return adduct
    return adduct[-1:] if adduct and adduct.endswith(("+", "-")) else "?"


def _attached_guards(guards, visible, text, sign):
    attached = []
    for other, info in guards:
        guard = other["excerpt"]
        if guard in visible or guard in text or text in guard or sign[-1] in info["guard_blocked"]:
            continue
        if info["case"]:
            return None
        attached.append(dict(lines=[other["first_line"], other["last_line"]], excerpt=guard))
    return attached


def _verified_documents(db, eligible, audit):
    """Validate both original files and scoped SQLite bytes on each request."""
    ready = {}
    sources = db.execute("""
        SELECT s.node_id,s.raw FROM json_each(?) q CROSS JOIN sources s
        WHERE s.node_id=q.value ORDER BY q.key""", (json.dumps(list(eligible)),))
    for key, raw in sources:
        doc, path, scoped = eligible[key]
        expected = doc["original_sha256"] or doc["sha256"]
        try:
            current = hashlib.sha256((_ROOT / path).read_bytes()).hexdigest()
        except OSError:
            current = None
        if current != expected or hashlib.sha256(raw).hexdigest() != doc["sha256"]:
            audit["stale_sources"].append(path)
        else:
            ready[key] = doc, path, scoped
    return ready


def _sections(records, guards, conditions, stats, path, visible, adduct, branches, audit, source_sha256):
    """Rebind indexed sections to one adduct group. Keep the full logical skip ledger."""
    skip = audit["skipped"]
    audit["scanned"]["sections"] += stats["sections"]
    skip.update(stats["skipped"])
    sign = _polarity(adduct)
    blocked = stats["polarity"].get(sign, 0)
    if blocked:
        skip["polarity"] += blocked
    untriggered = stats["sections"] - sum(stats["skipped"].values()) - blocked
    index = audit["reference_index"]
    for row, data in records:
        if sign[-1] in data["blocked"] or (data["radical"] and adduct != "[M]+"):
            continue
        index["candidate_sections"] += 1
        matches = _match(branches, data)
        if not matches:
            continue
        untriggered -= 1
        start, end, text = row["first_line"], row["last_line"], row["excerpt"]
        hits = [m for m in matches if m.get("verified_cells")]
        category = "diagnostic" if hits and data["layer"] == "reference" else data["layer"]
        # Experimental mentions are lookup hints, never authorization. In particular a
        # published energy may describe a counterexample, range, or reference compound.
        hints = conditions.get(row["section_id"], ())
        if hints:
            index["condition_hints"].append(dict(
                source=path, lines=[start, end], adduct=adduct,
                adduct_mentioned=("adduct", adduct) in hints,
                source_energy_ev=[v for k, v in hints if k == "collision_energy_ev"],
                source_ranges_ev=[v for k, v in hints if k == "energy_range_ev"],
                coincident_energy_ev=[v for k, v in hints if k == "collision_energy_ev" and v in index["measured_ev"]]))
        if hits:
            audit["fact_matches"] += sum(len(m["verified_cells"]) for m in hits)
            # Evidence eligibility is independent of what fits into a model request.
            eligible = category != "exception" and _attached_guards(guards, "", text, sign) is not None
            audit["fact_checks"].append(dict(source=path, lines=[start, end], rule=row["rule_code"], matches=hits,
                                             decision_eligible=eligible, source_sha256=source_sha256,
                                             scope_subtypes=sorted(TEMPLATE_RULE_SUBTYPES.get(path, ())),
                                             status="signal_only", visible_in_rules=text in visible))
        if text in visible:
            skip["already_visible"] += 1
            continue
        # A term is a search key only. Never add weights to a scaffold score.
        # Limit the advantage of long lists of common losses. Prefer co-occurring
        # terms from one branch over hits pooled across unrelated hypotheses.
        def priority(match):
            common = set(match["ion_terms"]) | set(match["loss_terms"])
            return ("precursor_formula" in match, category == "exception", bool(match.get("verified_cells")),
                    category == "comparison", len(common) >= 2,
                    bool(match["ion_terms"]), min(len(common), 3), bool(match["subtypes"]),
                    len(common) / max(1, len(data["formulas"])))

        rank = max(map(priority, matches))
        item = dict(source=path, lines=[start, end], kind=row["entry_kind"], layer=category,
                    matches=matches, excerpt=text)
        if category != "exception":
            attached = _attached_guards(guards, visible, text, sign)
            if attached is None:
                skip["incompatible_conditions"] += 1
                continue
            if attached:
                item["conditions"] = attached
        yield rank, item
    if untriggered:
        skip["no_trigger"] += untriggered


def retrieve_references(payload, plan, composition, adduct, mixed_polarity_files=(), *,
                        card=None, terms=(), capabilities=()):
    """Query indexed references after branch policy and source-integrity checks."""
    manifest = payload.get("context_manifest", {})
    paths = {"jiepu_agent/skills/" + r["path"].removeprefix("skills/")
             for name in ("injected_rules", "deferred_rules") for r in manifest.get(name, ())}
    paths.update("jiepu_agent/skills/" + p for p in mixed_polarity_files)
    active = plan["packet"] if not plan.get("full_review_reasons") else payload
    visible = {r["source"]: r["excerpt"].replace("\r\n", "\n") for r in active.get("rules", ())}
    branches = _branches(payload, plan, composition, card)
    audit = dict(status="ready", eligible_documents=0, mixed_polarity_files=list(mixed_polarity_files),
                 stale_sources=[], skipped=Counter(), fact_matches=0, fact_checks=[], layers=Counter(),
                 scanned=dict(packages=0, documents=0, sections=0), eligible_skills=[], excluded_sources=Counter())
    energies = getattr(card.spectrum, "collision_energies_ev", ()) if card is not None else ()
    audit["reference_index"] = dict(loaded_sections=0, candidate_sections=0, condition_hints=[],
                                    measured_ev=[format(Decimal(str(v)).normalize(), "f") for v in energies])
    ranked, eligible = [], {}
    if card is not None:
        dispatch.local_terms(branches, terms)
    try:
        with open_scaffold_kg() as db:
            docs = dispatch.catalog(db)
            audit["scanned"].update(packages=len({d["skill"] for d in docs}), documents=len(docs))
            for doc in docs:
                path = doc["path"].removeprefix("jiepu_agent/")
                if card is None and doc["path"] not in paths:
                    continue
                if (not re.fullmatch(r"skills/[\w-]+/(?:SKILL\.md|(?:rules|references)/[\w.-]+\.(?:md|py))", path)
                        or re.search(r"case|benchmark|database|quantitation", Path(path).stem, re.I)):
                    audit["excluded_sources"]["scope"] += 1
                    continue
                scoped = dispatch.applicable(path, branches, capabilities, adduct) if card else branches
                scope = TEMPLATE_RULE_SUBTYPES.get(path)
                scoped = {k: v for k,v in scoped.items() if not scope or not scope.isdisjoint(v["subtypes"])}
                if not scoped:
                    audit["excluded_sources"]["policy_or_branch"] += 1
                    continue
                audit["eligible_documents"] += 1
                if doc["skill"] not in audit["eligible_skills"]:
                    audit["eligible_skills"].append(doc["skill"])
                eligible[doc["node_id"]] = doc, path, scoped
            ready = _verified_documents(db, eligible, audit)
            candidates, guards, conditions = dispatch.lookup(db, ready, branches)
            audit["reference_index"]["loaded_sections"] = sum(len(v) for v in candidates.values())
            for key, (doc, path, scoped) in ready.items():
                records = candidates.get(key, ())
                if doc["role"] == "implementation_source":
                    for item in dispatch.static_matches(records, path, scoped):
                        ranked.append(((False, False, False, False, False, False, 0, False, 0), item))
                    continue
                stats = json.loads(doc["stats"])
                # A polarity or experimental condition from one precursor must
                # never authorize a different branch of the same spectrum.
                for sign in sorted({b.get("adduct") or adduct for b in scoped.values()}):
                    group = {k: b for k, b in scoped.items() if (b.get("adduct") or adduct) == sign}
                    for rank, item in _sections(records, guards.get(key, ()), conditions, stats, path,
                                                visible.get(path, ""), sign, group, audit,
                                                doc["original_sha256"] or doc["sha256"]):
                        if doc["role"] != "rule_document" and not any(
                                m.get("verified_cells") or m.get("precursor_formula") for m in item["matches"]):
                            audit["skipped"]["metadata_only"] += 1
                            continue
                        ranked.append((rank,item))
    except (sqlite3.Error, ValueError) as exc:
        audit.update(status="retrieval_error", error_type=type(exc).__name__)
        return [], audit
    ranked.sort(key=lambda pair: (tuple(-v for v in pair[0]), len(pair[1]["excerpt"]),
                                  pair[1]["source"], pair[1]["lines"]))
    audit["layers"].update(item["layer"] for _,item in ranked)
    return [r for _, r in ranked], audit


def fit_references(retrieval, available, count, *, count_batch=None):
    """Pack whole sections in rank order. A large one must not block smaller alternatives."""
    ranked, audit = retrieval
    items, deferred = [], []
    block = dict(review_status="source_extracted", scope=_SCOPE, items=items)

    def text(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    def strings(item):
        link = None
        if any("verified_cells" in m for m in item["matches"]):
            link = text({"source_signal_checks": [{"source": item["source"]}]})
        return text(item), link

    # Only reuse identical complete JSON strings within this retrieval. Removing a
    # previously covered guard changes token boundaries and requires a fresh count.
    window = 16
    prepared, sizes = [], {}

    def size(value):
        return sizes[value] if value in sizes else count(value)

    left = available
    if ranked and left > 0:
        left -= count(text({"kg_references": block}))
    covered = set()
    for pos, item in enumerate(ranked):
        if count_batch is not None and left > 0 and pos % window == 0:
            # Bound speculative work even if the next few items exhaust the budget.
            prepared = [strings(row) for row in ranked[pos:pos + window]]
            batch = list(dict.fromkeys(value for pair in prepared for value in pair if value is not None))
            sizes = dict(zip(batch, count_batch(batch), strict=True))
        key = (item["source"], *item["lines"]) + ((item["term"],) if "term" in item else ())
        if key in covered:
            continue
        if left <= 0:
            deferred.append([item["source"], *item["lines"]])
            continue
        body, link = prepared[pos % window] if prepared else strings(item)
        if "conditions" in item and covered:
            rest = [g for g in item["conditions"] if (item["source"], *g["lines"]) not in covered]
            if len(rest) != len(item["conditions"]):
                item = dict(item, conditions=rest)
                body = text(item)
        # Allow for the source link when moving cell checks into program_rule_execution.
        cost = size(body) + 1
        if link:
            cost += size(link)
        if cost <= left:
            items.append(item)
            covered.add(key)
            covered.update((item["source"], *g["lines"]) for g in item.get("conditions", ()))
            left -= cost
        else:
            deferred.append([item["source"], *item["lines"]])
    return block, dict(audit, available_tokens=available, matched=len(ranked), deferred=deferred,
                       covered_by_conditions=len(ranked) - len(items) - len(deferred))
