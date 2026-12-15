"""Reversible S3 path references within evidence already selected for delivery."""

_CANDIDATE_IDS = "formula_loss_candidate_ids"
_FRAGMENT_IDS = "fragment_candidate_ids"
_PATH_COLUMNS = (_CANDIDATE_IDS, _FRAGMENT_IDS)
_COMPOSITION_EDGES = frozenset({"formula_difference", "library_and_formula"})
_TOPOLOGY_FIELDS = ("branch_peak_ids", "convergence_peak_ids", "ambiguous_endpoint_pairs")
_EXCEPT = "except"

PATH_STEP_INSTRUCTIONS = (
    "path_step_references 恢复路径的 formula_loss_candidate_ids 与 fragment_candidate_ids。"
    "exceptions 每行为[路径行号,步号,差量候选ID,起离子ID,终离子ID]，行号和步号从0开始，显式值含null照录。"
    "无例外的步按前体、单一母式、loss_ids中的观测ID及possible_loss_formulas中该步唯一标签，"
    "在本包 strict_relations 还原后查唯一行，复制candidate_id、from_fragment_id、to_fragment_id。"
    "按步收集差量ID，离子列表取首起点及各步终点；相邻步共享一个端点。纯库步的离子值仅表示路径端点绑定。"
)
REVIEW_PATH_STEP_INSTRUCTIONS = (
    "完整复核的路径在 fragment_relationships；引用表只用 scaffold_required_records.strict_relations。"
)
BRANCH_TOPOLOGY_INSTRUCTIONS = (
    'branch_topology 的字段若为 {"except":[…]}，从包含 branch_topology 的对象里取同名汇总列表，按原顺序去掉列出的值。'
    "其余字段保留原值。"
)


def _strict_index(rows, defaults):
    """A repeated key is ambiguous even if the same IDs occur on both rows."""
    index = {}
    for row in rows:
        key = (row.get("precursor_hypothesis_id", defaults.get("precursor_hypothesis_id")),
               row.get("formula_candidate_id"), row.get("observation_id"), row.get("loss_formula"))
        if not all(isinstance(value, str) and value for value in key):
            continue
        ids = tuple(row.get(field) for field in ("candidate_id", "from_fragment_id", "to_fragment_id"))
        valid = (isinstance(ids[0], str) and isinstance(ids[2], str) and "from_fragment_id" in row
                 and (ids[1] is None or isinstance(ids[1], str)))
        index[key] = ids if key not in index and valid else None
    return index


def _path_steps(row, defaults, index):
    observations = row["loss_ids"]
    labels = row["possible_loss_formulas"]
    kinds = row["edge_evidence_kinds"]
    if not all(isinstance(items, list) for items in (observations, labels, kinds)):
        raise ValueError("Invalid S3 path step columns")
    if not observations or not len(observations) == len(labels) == len(kinds):
        raise ValueError("Invalid S3 path step count")
    hypothesis = row.get("precursor_hypothesis_id", defaults.get("precursor_hypothesis_id"))
    formulas = row.get("formula_candidate_ids", defaults.get("formula_candidate_ids"))
    formula = formulas[0] if isinstance(formulas, list) and len(formulas) == 1 else None
    for observation, losses, kind in zip(observations, labels, kinds):
        label = losses[0] if isinstance(losses, list) and len(losses) == 1 else None
        key = hypothesis, formula, observation, label
        if kind in _COMPOSITION_EDGES and all(isinstance(value, str) and value for value in key):
            yield index.get(key)
        else:
            yield None


def reference_path_steps(rows, strict_relations, path_defaults, strict_defaults):
    """Omit the ID arrays and write triples for all steps lacking an exact unique reference."""
    if not rows or not strict_relations or any(not all(field in row for field in _PATH_COLUMNS) for row in rows):
        return rows, {}, {}
    columns = {field: list(rows[0]).index(field) for field in _PATH_COLUMNS}
    if any(any(list(row).index(field) != at for field, at in columns.items()) for row in rows):
        return rows, {}, {}
    index = _strict_index(strict_relations, strict_defaults)
    exceptions, referenced = [], 0
    for row_number, row in enumerate(rows):
        candidates, fragments = (row[field] for field in _PATH_COLUMNS)
        steps = list(_path_steps(row, path_defaults, index))
        if (not isinstance(candidates, list) or not isinstance(fragments, list)
                or len(candidates) != len(steps) or len(fragments) != len(steps) + 1):
            return rows, {}, {}
        for step, inferred in enumerate(steps):
            original = candidates[step], fragments[step], fragments[step + 1]
            if inferred == original:
                referenced += 1
            else:
                exceptions.append([row_number, step, *original])
    if not referenced:
        return rows, {}, {}
    projected = [{key: value for key, value in row.items() if key not in columns} for row in rows]
    recipe = dict(columns=columns, exceptions=exceptions)
    return projected, recipe, dict(referenced_steps=referenced, explicit_steps=len(exceptions))


def restore_path_steps(rows, strict_relations, path_defaults, strict_defaults, recipe):
    """Reproduce the original arrays and key order before the caller verifies the full packet."""
    columns = recipe["columns"]
    if set(columns) != set(_PATH_COLUMNS) or len(set(columns.values())) != len(columns):
        raise ValueError("Invalid S3 path reference columns")
    exceptions = {}
    for row_number, step, candidate, source, target in recipe["exceptions"]:
        key = row_number, step
        if key in exceptions:
            raise ValueError("Duplicate S3 path step exception")
        exceptions[key] = candidate, source, target
    index = _strict_index(strict_relations, strict_defaults)
    restored = []
    for row_number, row in enumerate(rows):
        candidates, fragments = [], []
        for step, inferred in enumerate(_path_steps(row, path_defaults, index)):
            ids = exceptions.pop((row_number, step), inferred)
            if ids is None:
                raise ValueError("Unresolved S3 path step")
            candidate, source, target = ids
            if fragments:
                if source != fragments[-1]:
                    raise ValueError("Inconsistent S3 path ion binding")
            else:
                fragments.append(source)
            candidates.append(candidate)
            fragments.append(target)
        ids = {_CANDIDATE_IDS: candidates, _FRAGMENT_IDS: fragments}
        order = list(row)
        for field, position in sorted(columns.items(), key=lambda item: item[1]):
            if field in row or not 0 <= position <= len(order):
                raise ValueError("Misplaced S3 path reference column")
            order.insert(position, field)
        restored.append({field: row[field] if field in row else ids[field] for field in order})
    if exceptions:
        raise ValueError("S3 path step exception has no matching step")
    return restored


def reference_branch_topology(context, size):
    """Compare only already displayed lists, keeping local topology and original ordering."""
    rows = context.get("branch_topology")
    if not isinstance(rows, list):
        return rows, 0
    projected, count = [], 0
    for row in rows:
        result = dict(row)
        for field in _TOPOLOGY_FIELDS:
            values, summary = row.get(field), context.get(field)
            if isinstance(values, dict) and _EXCEPT in values:
                return rows, 0
            if isinstance(values, list) and values and isinstance(summary, list):
                excluded = [value for value in summary if value not in values]
                if [value for value in summary if value not in excluded] == values:
                    delta = {_EXCEPT: excluded}
                    if size(delta) < size(values):
                        result[field] = delta
                        count += 1
        projected.append(result)
    return projected, count


def restore_branch_topology(context, rows):
    restored = []
    for row in rows:
        result = dict(row)
        for field in _TOPOLOGY_FIELDS:
            delta = row.get(field)
            if isinstance(delta, dict) and set(delta) == {_EXCEPT}:
                result[field] = [value for value in context[field] if value not in delta[_EXCEPT]]
        restored.append(result)
    return restored
