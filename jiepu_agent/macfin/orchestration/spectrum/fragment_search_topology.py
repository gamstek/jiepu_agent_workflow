"""Bounded observation-sequence topology for peak paths."""
from collections import defaultdict, deque


def is_descending_graph(grouped):
    """Verify positive losses and rule out inconsistent cycles within a precursor."""
    outgoing = defaultdict(set)
    indegree = defaultdict(int)
    for (hypothesis, _), edges in grouped.items():
        for edge in edges:
            if not edge.delta > 0 or edge.source == edge.target:
                return False
            source, target = (hypothesis, edge.source), (hypothesis, edge.target)
            if target not in outgoing[source]:
                outgoing[source].add(target)
                indegree[target] += 1
                indegree.setdefault(source, 0)
    ready = deque(node for node, count in indegree.items() if not count)
    seen = 0
    while ready:
        node = ready.popleft()
        seen += 1
        for target in outgoing.get(node, ()):
            indegree[target] -= 1
            if not indegree[target]:
                ready.append(target)
    return seen == len(indegree)


SATURATED = -1


def record_witness(index, key, witness):
    previous = index.get(key)
    if previous is None:
        index[key] = witness
    elif previous != witness and previous != SATURATED:
        index[key] = SATURATED


def endpoint_sequences(grouped, successors, depth_limit, budget, descending, direct, observations, bits):
    """Propagate observations independently of how concrete paths are ranked.

    A topology transition examines a distinct compatible observation for a
    state in a layer. Direct edges are indexed up front. For general graphs,
    including an inconsistent cycle, the visited peak set is part of the state.
    """
    # Assign nonzero integer digits to observation IDs. A single witness is
    # its exact sequence packed in those digits. Once two sequences differ,
    # both take the same legal suffixes in this state and remain distinct.
    endpoints = defaultdict(dict, {branch: pairs.copy() for branch, pairs in direct.items()})
    layer = {}
    keep_visited = not descending
    for branch in sorted(grouped, key=lambda pair: tuple(part or "" for part in pair)):
        if depth_limit >= 2:
            for edge in grouped[branch]:
                if edge.source != edge.target:
                    visited = frozenset((edge.source, edge.target)) if keep_visited else None
                    state = branch, edge.source, edge.target, edge.target_ion, visited
                    record_witness(layer, state, observations[edge.observation])

    compact_options = {}

    def options_for(choices, terminal):
        key = id(choices), terminal
        if key not in compact_options:
            if terminal:
                by_target = defaultdict(list)
                for edge in choices:
                    known = by_target[edge.target]
                    observation = observations[edge.observation]
                    if len(known) < 2 and observation not in known:
                        known.append(observation)
                compact_options[key] = tuple((target, None, obs) for target, ids in by_target.items() for obs in ids)
            else:
                compact_options[key] = tuple(dict.fromkeys(
                    (e.target, e.target_ion, observations[e.observation]) for e in choices))
        return compact_options[key]

    transitions = 0
    for depth in range(2, depth_limit + 1):
        following = {}
        terminal = depth == depth_limit
        for (branch, source, target, ion, visited), witness in layer.items():
            for next_branch, choices in successors(branch, target, ion):
                next_endpoints = endpoints[next_branch]
                for next_target, next_ion, observation in options_for(choices, terminal):
                    if keep_visited and next_target in visited:
                        continue
                    pair = source, next_target
                    if terminal and next_endpoints.get(pair) == SATURATED:
                        continue
                    if transitions >= budget:
                        return endpoints, transitions, False
                    transitions += 1
                    extended = SATURATED if witness == SATURATED else (witness << bits) | observation
                    record_witness(next_endpoints, pair, extended)
                    if not terminal:
                        next_visited = visited | {next_target} if keep_visited else None
                        state = (next_branch, source, next_target, next_ion, next_visited)
                        record_witness(following, state, extended)
        if not following:
            break
        layer = following
    return endpoints, transitions, True
