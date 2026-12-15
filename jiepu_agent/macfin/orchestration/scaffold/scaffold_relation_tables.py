"""Reversible adjacency lists for one-to-one S3 observations and strict losses."""

import re
from itertools import groupby


GROUP_INSTRUCTIONS = (
    "strict_relations.groups 每组为[to_peak_id,to_fragment_id,edges]。按 edge_columns 读每条边，"
    "继承本组目标峰与碎片。边本身也是同 observation_id 的观测，遵守 observation_defaults；"
    "observations 另列未合并的观测。边尾有 library_match_formulas 时 match_status=available，"
    "缺尾列为 no_match。归属时复制组内两个目标 ID 和同一条边的 candidate_id（floss-…）、"
    "observation_id（loss…），分别对应 peak_id、fragment_candidate_id、loss_candidate_id、loss_observation_id。"
)
_OBSERVATION = ("observation_id", "from_peak_id", "to_peak_id", "delta_da", "match_status")
_LIBRARY = "library_match_formulas"
_RELATION = ("candidate_id", "observation_id", "to_fragment_id")
_VALUES = (("error_mda", "loss_pair"), ("loss_formula", "exact_mass", "error_mda"))
_EDGE = ("candidate_id", "observation_id", "from_peak_id", "delta_da")


def _ordinal(observation):
    key = observation["observation_id"]
    if not isinstance(key, str) or not re.fullmatch(r"loss[1-9][0-9]{0,17}", key):
        raise ValueError("Noncanonical S3 observation identifier")
    return int(key[4:])


def group_relations(relations, observations):
    """Join only a unique subset of an ordered observation table. Never pick a first hit."""
    if not relations or not observations:
        return None
    values = tuple(relations[0])[len(_RELATION):]
    if values not in _VALUES or any(tuple(row) != _RELATION + values for row in relations):
        return None
    by_id = {row["observation_id"]: row for row in observations}
    ids = {row["observation_id"] for row in relations}
    if (len(by_id) != len(observations) or len(ids) != len(relations) or not ids <= by_id.keys()
            or len({row["candidate_id"] for row in relations}) != len(relations)):
        return None
    try:
        order = [_ordinal(row) for row in observations]
    except ValueError:
        return None
    if any(left >= right for left, right in zip(order, order[1:])):
        return None

    def product(row):
        return by_id[row["observation_id"]]["to_peak_id"], row["to_fragment_id"]

    groups = []
    # Adjacent runs only. Regrouping nonadjacent occurrences would reorder evidence.
    for (peak, fragment), rows in groupby(relations, product):
        edges = []
        for row in rows:
            oid = row["observation_id"]
            obs = by_id[oid]
            edge = [row["candidate_id"], oid, obs["from_peak_id"], obs["delta_da"]]
            edge.extend(row[key] for key in values)
            if (tuple(obs) == (*_OBSERVATION, _LIBRARY) and obs["match_status"] == "available"
                    and isinstance(obs[_LIBRARY], list) and obs[_LIBRARY]):
                edge.append(obs[_LIBRARY])
            elif tuple(obs) != _OBSERVATION or obs["match_status"] != "no_match":
                return None
            edges.append(edge)
        groups.append([peak, fragment, edges])
    table = dict(group_columns=["to_peak_id", "to_fragment_id", "edges"],
                 edge_columns=[*_EDGE, *values, _LIBRARY], groups=groups)
    return table, [row for row in observations if row["observation_id"] not in ids]


def expand_relations(table, remaining):
    """Recover both original row orders before resolving assignment and path references."""
    columns = table["edge_columns"]
    values = tuple(columns[len(_EDGE):-1])
    if (table["group_columns"] != ["to_peak_id", "to_fragment_id", "edges"] or values not in _VALUES
            or columns != [*_EDGE, *values, _LIBRARY]):
        raise ValueError("Invalid grouped S3 relation columns")
    relations, observations = [], list(remaining)
    seen = {row["observation_id"] for row in remaining}
    for peak, fragment, edges in table["groups"]:
        for edge in edges:
            if len(edge) not in (len(columns) - 1, len(columns)):
                raise ValueError("Invalid grouped S3 edge width")
            item = dict(zip(columns, edge))
            oid = item["observation_id"]
            if oid in seen:
                raise ValueError("Repeated grouped S3 observation")
            seen.add(oid)
            relation = dict(candidate_id=item["candidate_id"], observation_id=oid, to_fragment_id=fragment)
            relation.update((field, item[field]) for field in values)
            relations.append(relation)
            obs = dict(observation_id=oid, from_peak_id=item["from_peak_id"], to_peak_id=peak,
                       delta_da=item["delta_da"], match_status="available" if _LIBRARY in item else "no_match")
            if _LIBRARY in item:
                obs[_LIBRARY] = item[_LIBRARY]
            observations.append(obs)
    observations.sort(key=_ordinal)
    return relations, observations
