"""Interpret explicitly named precursor-relative reference channels."""

import re
from collections import Counter

from .calculations import calc, format_formula, formula_counts


_PRECURSOR_ENDINGS = {"[M+H]+": "+H]+", "[M-H]-": "-H]-"}
_LOSS_TERM = re.compile(r"([1-9][0-9]*)?([A-Z][A-Za-z0-9]*)")


def named_channel_loss(channel: str | None, adduct: str | None) -> str | None:
    """Return the total neutral formula for an explicit loss and unchanged adduct."""
    ending = _PRECURSOR_ENDINGS.get(adduct)
    if not channel or not ending or not channel.startswith("[M-") or not channel.endswith(ending):
        return None
    counts = Counter()
    for expression in channel[3:-len(ending)].split("-"):
        term = _LOSS_TERM.fullmatch(expression)
        if term is None:
            return None
        try:
            atoms = formula_counts(term[2])
        except ValueError:
            return None
        if any(count <= 0 for count in atoms.values()):
            return None
        coefficient = int(term[1] or 1)
        for element, count in atoms.items():
            counts[element] += coefficient * count
    return format_formula(counts)


def reference_channel_losses(table: str | None, adduct: str | None) -> dict[str, str]:
    """Index only explicit relative channels declared by the requested reference table."""
    return {channel: loss for channel in calc._SCORING_TABLES.get(table, {}).get("channels", ())
            if (loss := named_channel_loss(channel, adduct)) is not None}


def incremental_channel_loss(first_loss: str, second_loss: str) -> str | None:
    """Return the positive increment when the first cumulative loss nests in the second."""
    try:
        first, second = formula_counts(first_loss), formula_counts(second_loss)
    except ValueError:
        return None
    if any(second.get(element, 0) < count for element, count in first.items()):
        return None
    return format_formula({element: count - first.get(element, 0) for element, count in second.items()}) or None


def check_assignment_channels(candidate, plan):
    """Retain the verified composition when an explicit precursor label contradicts it."""
    adducts = {(r["formula_candidate_id"], r["precursor_hypothesis_id"]): r["adduct"]
               for r in plan["bound_sources"] if r["subtype"] == candidate.subtype
               and r["formula_candidate_id"] == candidate.formula_candidate_id}
    if len(adducts) != 1:
        return candidate, []
    ((formula_id, hypothesis_id), adduct), = adducts.items()
    records = plan["required_records"]
    visible = records if plan["full_review_reasons"] else plan["packet"]
    visible_ids = {r["candidate_id"] for r in visible["strict_relations"]}
    direct = {(r["candidate_id"], r["observation_id"], r["to_fragment_id"], r["assignment_fields"]["peak_id"]): r
              for r in records["strict_relations"] if r["source_kind"] == "precursor"
              and (r["formula_candidate_id"], r["precursor_hypothesis_id"]) == (formula_id, hypothesis_id)
              and r["candidate_id"] in visible_ids}
    assignments = list(candidate.peak_assignments)
    conflicts = []
    for index, assignment in enumerate(assignments):
        if assignment.explanation_basis != "composition_relation":
            continue
        relation = direct.get((assignment.loss_candidate_id, assignment.loss_observation_id,
                               assignment.fragment_candidate_id, assignment.peak_id))
        if not relation:
            continue
        channel = assignment.channel.strip().replace("−", "-")
        expected = named_channel_loss(channel, adduct) if len(channel) <= 128 else None
        if not expected or expected == relation["loss_formula"]:
            continue
        conflicts.append(dict(candidate_id=candidate.candidate_id, formula_candidate_id=formula_id,
                              precursor_hypothesis_id=hypothesis_id, peak_id=assignment.peak_id,
                              loss_candidate_id=assignment.loss_candidate_id, channel=assignment.channel,
                              expected=expected, observed=relation["loss_formula"]))
        assignments[index] = assignment.model_copy(update={"channel": "composition_relation"})
    if not conflicts:
        return candidate, []
    return candidate.model_copy(update={"peak_assignments": tuple(assignments)}), conflicts
