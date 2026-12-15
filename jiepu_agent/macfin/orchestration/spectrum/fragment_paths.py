"""Bounded conditional loss paths on the precomputed peak graph."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from heapq import heappop, heappush, heapreplace
from itertools import chain, count
import json
from math import isfinite

from .fragment_search_bounds import PathBounds
from .fragment_search_topology import SATURATED, endpoint_sequences, is_descending_graph, record_witness
from .spectrum_evidence import PRECURSOR_PPM, fragment_mass_tier


def path_search_inputs(card, formulas, losses, screen):
    """Supply only branch keys and ranking hints to the recorded S3 tool."""
    hypotheses = {f["candidate_id"]: f["precursor_hypothesis_id"] for f in formulas}
    strict_parents = {f["candidate_id"] for f in formulas
                      if not f.get("mass_conflict") and float(f["ppm_abs"]) <= PRECURSOR_PPM}
    strict_ions = {f.candidate_id for f in card.fragment_formula_candidates
                   if f.formula_candidate_id in hypotheses and fragment_mass_tier(f.model_dump()) == "strict"}
    strict = [r["candidate_id"] for r in losses if r["to_fragment_id"] in strict_ions and
              (r["from_fragment_id"] in strict_ions if r["from_fragment_id"] is not None
               else r["formula_candidate_id"] in strict_parents)]

    # A channel shared by all comparable subtypes cannot distinguish them.
    # Use the full source records before the model view is truncated.
    subtypes, hits = defaultdict(set), defaultdict(set)
    for row in screen.get("source_evidence", screen.get("rows", ())):
        fid = row["formula_candidate_id"]
        if (fid not in hypotheses or row.get("precursor_hypothesis_id", hypotheses[fid]) != hypotheses[fid]
                or not row.get("composition_option_count", 1)
                or row["missing_peak_applicability"].get("status") == "unavailable"):
            continue
        subtypes[fid].add(row["subtype"])
        for hit in row["diagnostic_hits"]:
            if hit.get("peak_id"):
                hits[fid, hit["peak_id"], hit["channel"]].add(row["subtype"])
    distinguishing = defaultdict(set)
    for (fid, peak, _), matched in hits.items():
        if matched < subtypes[fid]:
            distinguishing[fid].add(peak)
    return dict(formula_hypotheses=hypotheses, strict_loss_candidate_ids=sorted(strict),
                distinguishing_peak_ids={fid: sorted(ids) for fid, ids in distinguishing.items()})


@dataclass(frozen=True, slots=True)
class _Edge:
    observation: str
    source: str | None
    target: str
    delta: float
    labels: tuple[str, ...]
    candidate: str | None
    source_ion: str | None
    target_ion: str | None
    kind: str
    strict: bool


def _branches(graph, losses, hypotheses, strict):
    candidates = {row["candidate_id"]: row for row in losses}
    active = set(hypotheses.values()) if hypotheses is not None else None
    grouped = defaultdict(list)
    for obs in graph["edges"]:
        h = obs.get("precursor_hypothesis_id")
        if active is not None and h not in active:
            continue
        base = (obs["observation_id"], obs["from_peak_id"], obs["to_peak_id"], float(obs["delta_da"]))
        library = tuple(sorted(set(obs["library_loss_formulas"])))
        matched = False
        for cid in obs["formula_loss_candidate_ids"]:
            row = candidates.get(cid)
            if not row or row["observation_id"] != base[0]:
                continue
            fid = row["formula_candidate_id"]
            if hypotheses is not None and (fid not in hypotheses or hypotheses[fid] != h):
                continue
            label = row["loss_formula"]
            kind = "library_and_formula" if label in library else "formula_difference"
            grouped[h, fid].append(_Edge(*base, (label,), cid, row.get("from_fragment_id"),
                                         row.get("to_fragment_id"), kind, cid in strict))
            matched = True
        # Library-only observations are shared within this hypothesis. Never
        # offer an unbound bypass around an existing composition constraint.
        if not matched and library:
            grouped[h, None].append(_Edge(*base, library, None, None, None, "library_match", False))
    return grouped


def _junctions(edges):
    outgoing = defaultdict(lambda: defaultdict(set))
    incoming = defaultdict(lambda: defaultdict(set))
    for e in edges:
        outgoing[e.source][e.source_ion].add(e.target)
        incoming[e.target][e.target_ion].add(e.source)

    def multiple(neighbors):
        # Unbound library edges can accompany any one ion at this peak.
        common = neighbors.get(None, set())
        return any(len(others | common) > 1 for others in neighbors.values())

    return ({pid for pid, rows in outgoing.items() if multiple(rows)},
            {pid for pid, rows in incoming.items() if multiple(rows)})


def _repeated(route):
    counts = Counter(term for e in route for term in e.labels)
    return sorted(label for label, n in counts.items() if n > 1)


def _path(branch, route):
    h, fid = branch
    observations = [e.observation for e in route]
    candidates = [e.candidate for e in route]
    identity = json.dumps([h, fid, observations, candidates], separators=(",", ":"))
    ions = [route[0].source_ion]
    for e in route:
        ions[-1] = ions[-1] or e.source_ion
        ions.append(e.target_ion)
    return dict(path_id="path-" + sha256(identity.encode()).hexdigest()[:12], precursor_hypothesis_id=h,
                formula_candidate_ids=[fid] if fid else [], peak_ids=[route[0].source, *(e.target for e in route)],
                loss_ids=observations, formula_loss_candidate_ids=candidates, fragment_candidate_ids=ions,
                possible_loss_formulas=[list(e.labels) for e in route], repeated_loss_formulas=_repeated(route),
                net_loss_da=sum(e.delta for e in route), edge_evidence_kinds=[e.kind for e in route])


def _key(values):
    return tuple(v or "" for v in values)


def topology_summary(topology):
    """Project the union of already proven junctions, never pool degrees across branches."""
    return dict(branch_peak_ids=sorted({p for row in topology for p in row["branch_peak_ids"]}, key=lambda p: p or ""),
                convergence_peak_ids=sorted({p for row in topology for p in row["convergence_peak_ids"]}),
                ambiguous_endpoint_pairs=[list(pair) for pair in sorted(
                    {tuple(p) for row in topology for p in row["ambiguous_endpoint_pairs"]}, key=_key)])


def _ambiguous(witness, common):
    return common != SATURATED and (witness == SATURATED or
                                   (witness is not None and common is not None and witness != common))


def _branch_topology(junctions, endpoints):
    topology = []
    for branch in sorted(junctions, key=_key):
        h, fid = branch
        forks, merges = junctions[branch]
        local = endpoints[branch]
        common = endpoints.get((h, None), {}) if fid else {}
        # Universal library junctions and alternatives are already represented
        # under (h, None). Only record additional, conditional findings here.
        if common:
            common_forks, common_merges = junctions[h, None]
            forks, merges = forks - common_forks, merges - common_merges
        ambiguous = [list(pair) for pair in sorted(
            (pair for pair, witness in local.items() if _ambiguous(witness, common.get(pair))), key=_key)]
        if forks or merges or ambiguous:
            topology.append(dict(precursor_hypothesis_id=h, formula_candidate_id=fid,
                                 branch_peak_ids=sorted(forks, key=lambda p: p or ""),
                                 convergence_peak_ids=sorted(merges), ambiguous_endpoint_pairs=ambiguous))
    return topology


@dataclass(frozen=True, slots=True)
class _RankedRoute:
    key: tuple
    branch: tuple
    route: tuple

    def __lt__(self, other):
        # heapq is a min-heap; keep the worst retained path at its root.
        return self.key > other.key


class _PathSelection:
    def __init__(self, capacity):
        self.capacity = capacity
        self.best_by_branch = {}
        self.top = []
        self.found = 0

    def add(self, rank, branch, route):
        key = rank, _key(branch), self.found
        self.found += 1
        entry = _RankedRoute(key, branch, route)
        leader = self.best_by_branch.get(branch)
        if leader is None or key < leader.key:
            self.best_by_branch[branch] = entry
        if len(self.top) < self.capacity:
            heappush(self.top, entry)
        elif self.top and key < self.top[0].key:
            heapreplace(self.top, entry)

    def could_improve(self, branch, rank):
        key = rank, _key(branch)
        leader = self.best_by_branch.get(branch)
        if leader is None or key <= leader.key[:2]:
            return True
        return self.capacity > 0 and (len(self.top) < self.capacity or key <= self.top[0].key[:2])

    def paths(self):
        leaders = sorted(self.best_by_branch.values(), key=lambda entry: entry.key)
        if len(leaders) >= self.capacity:
            selected = leaders[:self.capacity]
        else:
            leader_ordinals = {entry.key[-1] for entry in leaders}
            # Of the raw top K, at most one entry per represented branch
            # will be moved to the front. The remaining entries fill K.
            rest = sorted((entry for entry in self.top if entry.key[-1] not in leader_ordinals),
                          key=lambda entry: entry.key)
            selected = (leaders + rest)[:self.capacity]
        return [_path(entry.branch, entry.route) for entry in selected]


def search_paths(graph, formula_losses, peak_intensities, *, max_paths, max_depth, max_expansions,
                 formula_hypotheses, strict_loss_candidate_ids, distinguishing_peak_ids,
                 max_topology_transitions=60000, adaptive_search=True):
    if min(max_paths, max_depth, max_expansions, max_topology_transitions) < 0 or max_expansions > 6000:
        raise ValueError("Path budgets must be nonnegative and edge expansions cannot exceed 6000")
    grouped = _branches(graph, formula_losses, formula_hypotheses, set(strict_loss_candidate_ids))
    strengths = {pid: float(value) for pid, value in peak_intensities.items()}
    distinguishing = {fid: set(ids) for fid, ids in distinguishing_peak_ids.items()}
    junctions = {}
    ranked_endpoints = defaultdict(dict)
    observation_codes = {obs: index for index, obs in enumerate(dict.fromkeys(
        e.observation for edges in grouped.values() for e in edges), start=1)}
    observation_bits = len(observation_codes).bit_length()
    for branch, edges in grouped.items():
        h, fid = branch
        shared = grouped.get((h, None), ()) if fid else ()
        junctions[branch] = _junctions(chain(edges, shared))
        for e in edges:
            record_witness(ranked_endpoints[branch], (e.source, e.target), observation_codes[e.observation])

    @cache
    def peak_features(branch, peak):
        if peak is None:
            return False, False, False, 0.0
        forks, merges = junctions[branch]
        value = strengths.get(peak, 0.0)
        return value > 3, peak in distinguishing.get(branch[1], ()), peak in forks or peak in merges, value

    def rank_one(branch, edge):
        source_strong, source_distinguishes, source_junction, source_value = peak_features(branch, edge.source)
        target_strong, target_distinguishes, target_junction, target_value = peak_features(branch, edge.target)
        strict = -edge.strict
        return (-source_strong - target_strong, -source_distinguishes - target_distinguishes, strict, strict,
                -(edge.candidate is not None), 0, -source_junction - target_junction, -(source_value + target_value),
                edge.source is not None, -1, ((edge.observation, edge.candidate or ""),))

    def rank(branch, route):
        strong = distinguishing_count = junction_count = 0
        intensity = 0.0
        for peak in (route[0].source, *(edge.target for edge in route)):
            strong_peak, discriminator, junction, value = peak_features(branch, peak)
            strong += strong_peak
            intensity += value
            distinguishing_count += discriminator
            junction_count += junction

        # Compare labels only within this chain. Count each label once per
        # step, and build the complete repeat list only for returned paths.
        strict = supported = label_count = 0
        labels = set()
        for edge in route:
            strict += edge.strict
            supported += edge.candidate is not None
            label_count += len(edge.labels)
            labels.update(edge.labels)
        repeated = label_count > len(labels)
        return (-strong, -distinguishing_count, -(strict == len(route)), -strict, -supported,
                -repeated, -junction_count, -intensity, route[0].source is not None, -len(route),
                tuple((e.observation, e.candidate or "") for e in route))

    # One heap per (hypothesis, formula). A heap item holds just one pending
    # sibling from a shared sorted adjacency list, even for very high fan-out.
    queues = defaultdict(list)
    sequence = count()

    def schedule(branch, prefix, options, index=0):
        if index < len(options):
            route = prefix + (options[index],)
            priority = rank(branch, route) if prefix else rank_one(branch, route[0])
            heappush(queues[branch], (priority, next(sequence), route, options, index))

    # Index both unbound and ion-bound transitions. Filtering after the heap
    # pop would allow incompatible ion alternatives to exhaust a small budget.
    adjacency = defaultdict(lambda: defaultdict(list))
    by_ion = defaultdict(list)
    for branch, edges in grouped.items():
        h, fid = branch
        edges.sort(key=lambda e: rank_one(branch, e))
        for e in edges:
            adjacency[h, e.source][fid].append(e)
            by_ion[h, e.source, fid, e.source_ion].append(e)

    @cache
    def successors(branch, target, target_ion):
        h, fid = branch
        buckets = adjacency.get((h, target), {})
        if fid is None:
            return tuple(((h, other), choices) for other, choices in buckets.items())
        result = []
        if None in buckets:
            result.append((branch, buckets[None]))
        if target_ion is None:
            if fid in buckets:
                result.append((branch, buckets[fid]))
        else:
            for ion in (target_ion, None):
                if choices := by_ion.get((h, target, fid, ion)):
                    result.append((branch, choices))
        return tuple(result)

    descending = is_descending_graph(grouped)
    endpoints, topology_transitions, topology_complete = endpoint_sequences(
        grouped, successors, max_depth, max_topology_transitions, descending,
        ranked_endpoints, observation_codes, observation_bits)
    # Only discard ranked candidates once all topology that could depend on
    # them has been evaluated. The bounded fallback remains available for
    # cyclic inputs, very deep callers and nonfinite ranking inputs.
    bounds = (PathBounds(successors, peak_features)
              if adaptive_search and topology_complete and descending and max_depth <= 3
              and all(map(isfinite, strengths.values())) else None)
    if max_depth >= 2:
        for branch, edges in sorted(grouped.items(), key=lambda item: _key(item[0])):
            seeds = [e for e in edges if e.source != e.target and successors(branch, e.target, e.target_ion)]
            schedule(branch, (), seeds)

    selection = _PathSelection(max_paths)
    expanded = 0
    bound_pruned = 0
    while queues and expanded < max_expansions:
        # Alternate nonempty branches. A library prefix binds to a specific
        # formula when it first reaches a composition edge.
        for branch in sorted(queues, key=lambda b: (queues[b][0][0], _key(b))):
            if expanded >= max_expansions:
                break
            priority, _, route, options, index = heappop(queues[branch])
            prefix = route[:-1]
            discard = False
            if bounds is not None and expanded >= 1000:
                if len(route) == max_depth:
                    # The remaining terminal siblings share a source and
                    # their order preserves the count of strong peaks. The
                    # next four fields also retain their order when the list
                    # uses the final branch's discriminator set.
                    same_discriminators = (route[-1].candidate is not None or branch[1] is None
                                           or branch[1] not in distinguishing)
                    leading = priority[:5] if same_discriminators else priority[:1]
                    discard = not selection.could_improve(branch, leading)
                if not discard:
                    discard = not any(selection.could_improve(final, optimistic)
                                      for final, optimistic in bounds.candidates(
                                          branch, prefix, options, index, max_depth))
            if discard:
                # One pending sibling group, including all descendants
                # reachable through its still-unvisited alternatives.
                bound_pruned += 1
                if not queues[branch]:
                    del queues[branch]
                continue
            expanded += 1
            schedule(branch, prefix, options, index + 1)
            if not queues[branch]:
                del queues[branch]
            last = route[-1]
            if len(route) > 1:
                if any(e.source == last.target for e in route):
                    continue
                selection.add(priority, branch, route)
                pair = route[0].source, last.target
                known = ranked_endpoints[branch]
                if known.get(pair) != SATURATED:
                    witness = 0
                    for e in route:
                        witness = (witness << observation_bits) | observation_codes[e.observation]
                    record_witness(known, pair, witness)
            if len(route) < max_depth:
                for next_branch, choices in successors(branch, last.target, last.target_ion):
                    schedule(next_branch, route, choices)

    if not topology_complete:
        # Ranking may have observed additional valid witnesses. Any remaining
        # pair without two witnesses is unresolved unless ranking exhausted
        # its frontier without pruning.
        for branch, pairs in ranked_endpoints.items():
            for pair, witness in pairs.items():
                record_witness(endpoints[branch], pair, witness)
        topology_complete = not queues and not bound_pruned
    topology = _branch_topology(junctions, endpoints)
    topology_additions = 0
    for row in topology:
        h, fid = row["precursor_hypothesis_id"], row["formula_candidate_id"]
        local = ranked_endpoints[h, fid]
        common = ranked_endpoints.get((h, None), {}) if fid else {}
        topology_additions += sum(not _ambiguous(local.get(tuple(pair)), common.get(tuple(pair)))
                                  for pair in row["ambiguous_endpoint_pairs"])
    stop_reason = "expansion_limit" if queues else "proven_bound" if bound_pruned else "exhausted"
    ambiguity_scope = ("端点歧义已在搜索深度内核对" if topology_complete
                       else "端点歧义仅列出已核实项，未列项仍可能未知")
    return dict(paths=selection.paths(), **topology_summary(topology), branch_topology=topology,
                search_stats=dict(expanded=expanded, expansion_limit_reached=bool(queues), paths_found=selection.found,
                                  stop_reason=stop_reason, bound_pruned=bound_pruned, topology_complete=topology_complete,
                                  topology_transitions=topology_transitions, topology_budget=max_topology_transitions,
                                  topology_additions=topology_additions, branch_count=len(grouped),
                                  branches_with_paths=len(selection.best_by_branch)),
                scope=f"按前体和母式分支统计，连接相邻的同一碎片候选。纯库边不限母式。最多{max_depth}级，输出前{max_paths}条，"
                      f"最多展开{max_expansions}条边（本次{expanded}）。{ambiguity_scope}，不能据此确证机制。")
