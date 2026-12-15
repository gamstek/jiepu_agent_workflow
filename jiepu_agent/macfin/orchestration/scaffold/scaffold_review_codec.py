"""Lossless sharing of repeated evidence inside one S3 local review."""

import json
from collections import Counter
from copy import deepcopy


REVIEW_POOL = "review_evidence_pool"
REVIEW_REF = "$review_evidence"
REVIEW_POOL_INSTRUCTIONS = (
    "\n复核包中的 {\"$review_evidence\":n} 代表 review_evidence_pool 从零开始的第 n 项，"
    "在当前位置替换为该项。索引只用于还原，答复必须使用原始业务ID。"
)
_ROOTS = {"candidate_targets", "peak_targets", "kg_ranking_evidence", "review_lookup"}
_LISTS = {"evidence_refs", "evidence_ids"}
_ROWS = {
    "alternatives", "retention_anchors", "verified_fragment_steps", "observations",
    "aligned_precursor_channels", "aligned_diagnostic_channels",
}


def _key(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _visit(value, transform, field=""):
    if isinstance(value, dict):
        return {key: _visit(child, transform, key) for key, child in value.items()}
    if not isinstance(value, list):
        return value
    if field in _LISTS and value and all(isinstance(item, str) for item in value):
        return transform(value, value)
    rows = []
    for row in value:
        if field in _ROWS and isinstance(row, dict):
            rows.append(transform(row, _visit(row, transform)))
        else:
            rows.append(_visit(row, transform))
    return rows


def pack_local_review(payload):
    """Share only byte-identical evidence. Target anchors and order remain visible."""
    if REVIEW_POOL in payload or f'"{REVIEW_REF}"' in _key(payload):
        return payload
    counts = Counter()

    def collect(raw, walked):
        counts[_key(raw)] += 1
        return walked

    for field, value in payload.items():
        if field in _ROOTS:
            _visit(value, collect)
    pool, positions, used = [], {}, set()

    def encode(raw, walked):
        key = _key(raw)
        if counts[key] < 2 or len(key) < 44:
            return walked
        if key not in positions:
            positions[key] = len(pool)
            pool.append(raw)
        index = positions[key]
        used.add(index)
        return {REVIEW_REF: index}

    result = {
        field: _visit(value, encode) if field in _ROOTS else value
        for field, value in payload.items()
    }
    if not used:
        return payload
    # A shared row can subsume nested shared data. Renumber visible indices only.
    visible = set()

    def scan(value):
        if isinstance(value, dict):
            if REVIEW_REF in value:
                visible.add(value[REVIEW_REF])
            else:
                for child in value.values():
                    scan(child)
        elif isinstance(value, list):
            for child in value:
                scan(child)

    scan(result)
    order = sorted(visible)
    renumber = {old: new for new, old in enumerate(order)}

    def rewrite(value):
        if isinstance(value, dict):
            if REVIEW_REF in value:
                return {REVIEW_REF: renumber[value[REVIEW_REF]]}
            return {key: rewrite(child) for key, child in value.items()}
        if isinstance(value, list):
            return [rewrite(child) for child in value]
        return value

    return {**rewrite(result), REVIEW_POOL: [pool[index] for index in order]}


def unpack_local_review(payload):
    pool = payload.get(REVIEW_POOL)
    if not isinstance(pool, list):
        raise ValueError("Invalid S3 review evidence pool")

    def restore(value):
        if isinstance(value, dict):
            if REVIEW_REF in value:
                index = value[REVIEW_REF]
                if len(value) != 1 or type(index) is not int or not 0 <= index < len(pool):
                    raise ValueError("Invalid S3 review evidence reference")
                return deepcopy(pool[index])
            return {key: restore(child) for key, child in value.items()}
        if isinstance(value, list):
            return [restore(child) for child in value]
        return value

    return {key: restore(value) for key, value in payload.items() if key != REVIEW_POOL}
