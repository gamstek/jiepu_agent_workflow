"""Budgeted ring partitions for S5 construction. No evidence or score is created here."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import permutations, product
from math import fsum, isfinite
from pathlib import Path


_A = ("5", "6", "7", "8")
_B = ("2'", "3'", "4'", "5'", "6'")
_A_SOURCE = "skills/polyphenol-class-scoring-ms2/rules/flavone-flavonol-scoring.md"


def _a_position_hint(plan, trials):
    """DI-1 can suggest a trial, never prove 5,7 or transfer to another subtype."""
    if plan["core_subtype"] not in ("flavone", "flavonol"):
        return None
    trial = next((t for t in trials if t.get("rule") == "DI-1" and t.get("peak_id")
                  and t["a_ring"].get("hydroxy") == 2), None)
    if not trial:
        return None
    try:
        lines = (Path(__file__).resolve().parents[3] / _A_SOURCE).read_text(encoding="utf8").splitlines()
    except (OSError, UnicodeError):
        return None
    # Digest of the general 5,7 fingerprint statement only (lines 72–73).
    digest = sha256("\n".join(lines[71:73]).encode()).hexdigest()
    if digest != "22f32b2594fe80be862ed1bb55dc216d2cb1535712d130aec3e503c8291743ed":
        return None
    return dict(peak_id=trial["peak_id"], ring="A", source=_A_SOURCE, line=72, scope_sha256=digest, rule_key="DI-1",
                positions={"hydroxy": ["5", "7"]}, counts=trial["a_ring"])


@lru_cache(maxsize=512)
def _forms(ring, locked, names):
    """At most 5! local assignments. A is fused, only the pendant B can be reflected."""
    free = locked.count("")
    labels = names + ("",) * (free - len(names))
    forms = {}
    for perm in permutations(labels):
        it = iter(perm)
        row = tuple(name or next(it) for name in locked)
        key = min(row, row[::-1]) if ring == _B else row
        forms.setdefault(key, row)

    def priority(row):
        # Spread A substitutions apart. On B, sample sites far from the linker
        # first. Both are search order only; they never authorize a site claim.
        occupied = tuple(i for i, name in enumerate(row) if name)
        cost = (sum(j == i + 1 for i, j in zip(occupied, occupied[1:])) if ring == _A
                else sum(abs(i - 2) for i in occupied))
        return cost, occupied, row
    return tuple(sorted(forms.values(), key=priority))


def _positions_fit(hint, ring, row):
    positions = hint.get("positions")
    if not positions:
        return True
    views = (row, row[::-1]) if ring == _B else (row,)
    return any(all(pos in ring and view[ring.index(pos)] == name
                   for name, sites in positions.items() for pos in sites) for view in views)


def _matches(hint, counts):
    expected = hint["counts"]
    if hint.get("minimum", bool(hint.get("positions"))):
        return all(counts[name] >= value for name, value in expected.items())
    return all(counts[name] == value for name, value in expected.items())


def _support(hints):
    # One peak may admit multiple ring assignments or multiple published rows.
    # Preserve the best compatible interpretation once and only once.
    unique = {}
    for hint in hints:
        pid = hint["peak_id"]
        weight = hint.get("intensity", 0.) * (0.5 if hint.get("mark") == "+" else 1.)
        if pid not in unique or weight > unique[pid][0]:
            unique[pid] = weight, hint
    return (fsum(w for w, _ in unique.values()), len(unique)), [r for _, r in unique.values()]


def _partitions(remaining, free_a, free_b, free_c):
    """Split multiplicities before picking positions, including the optional C-ring site."""
    for c in ("", *remaining) if free_c else ("",):
        counts = remaining.copy()
        if c:
            counts[c] -= 1
        for split in product(*(range(n + 1) for n in counts.values())):
            if sum(split) <= free_a and sum(counts.values()) - sum(split) <= free_b:
                a = Counter(dict(zip(counts, split)))
                yield tuple(a.elements()), tuple((counts - a).elements()), c


def site_placements(plan, fixed, groups, trials, hints, budget):
    """Return bounded trial edits, or None if this plan lacks the standard two-ring map."""
    atoms = {s["position"]: s["atom_index"] for s in plan["sites"]}
    if (len(atoms) != len(plan["sites"]) or not set(_A + _B) <= atoms.keys()
            or any(s["region"] != ("A" if s["position"] in _A else "B") for s in plan["sites"]
                   if s["position"] in _A + _B)):
        return None
    other = atoms.keys() - set(_A + _B)
    if len(other) > 1 or other - {"2", "3"}:
        return None
    c_site = atoms[next(iter(other))] if other else None
    held = {e["atom_index"]: e["modification_name"] for e in fixed}
    locked_a = tuple(held.get(atoms[k], "") for k in _A)
    locked_b = tuple(held.get(atoms[k], "") for k in _B)
    checked = [h for h in hints if h.get("ring") in ("A", "B") and h.get("source") and h.get("peak_id")
               and h.get("counts") and all(type(n) is int and n >= 0 for n in h["counts"].values())
               and isinstance(h.get("intensity"), (int, float)) and isfinite(h["intensity"])
               and 0 < h["intensity"] <= 100]
    a_hint = _a_position_hint(plan, trials)

    branches = []
    free_c = c_site is not None and c_site not in held
    for a, b, c in _partitions(Counter(dict(groups)), locked_a.count(""), locked_b.count(""), free_c):
        counts = {"A": Counter(a + locked_a), "B": Counter(b + locked_b)}
        on_rings = not c and c_site not in held
        compatible = on_rings and any(t["a_ring"] and all(counts["A"][k] == v
                                    for k, v in t["a_ring"].items()) for t in trials)
        local = [h for h in checked if on_rings and _matches(h, counts[h["ring"]])]
        if compatible and a_hint and all(counts["A"][k] == v for k, v in a_hint["counts"].items()):
            local.append(a_hint)
        forms = []
        for name, ring, locked, additions in (("A", _A, locked_a, a), ("B", _B, locked_b, b)):
            rows = _forms(ring, locked, additions)
            positional = [h for h in local if h["ring"] == name and h.get("positions")]
            if positional:
                rows = sorted(rows, key=lambda row: sum(not _positions_fit(h, ring, row) for h in positional))
            forms.append(rows)
        na, nb = len(a) + len(_A) - locked_a.count(""), len(b) + len(_B) - locked_b.count("")
        topology = (not on_rings, abs(na - nb), -na)
        branches.append((compatible, local, topology, c, product(*forms)))

    # Sweep across count partitions before revisiting a partition. Each branch's
    # first placement has its supported local positions first, subject to fixed edits.
    result = []
    while branches and len(result) < budget:
        wave = []
        active = []
        for branch in branches:
            compatible, local, topology, c, pairs = branch
            pair = next(pairs, None)
            if pair is None:
                continue
            active.append(branch)
            a, b = pair
            rank, matched = _support(h for h in local if (
                _positions_fit(h, _A, a) if h["ring"] == "A" else _positions_fit(h, _B, b)))
            priority = (not compatible, -rank[0], -rank[1], topology)
            wave.append((priority, a + b, c, matched))
        branches = active
        wave.sort(key=lambda row: row[0])
        for priority, labels, c, matched in wave[:budget - len(result)]:
            edits = list(fixed)
            edits.extend(dict(atom_index=atoms[pos], modification_name=name)
                         for pos, name in zip(_A + _B, labels) if name and atoms[pos] not in held)
            if c:
                edits.append(dict(atom_index=c_site, modification_name=c))
            result.append((edits, priority[:3], matched))
    return result
