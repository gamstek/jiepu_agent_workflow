"""Short S3 composition replies. Resolve only references visible in this exact request."""
from collections import Counter
from copy import deepcopy
import re

from .legacy_scaffold_table import recorded_request_payload


VERSION = "direct_peaks_v3"
INSTRUCTIONS = (
    "\n输出要求：直接前体组成关系用 DirectPeaks。对每个候选把证据、通道和置信度相同的所选峰合并为一项，"
    "direct_peaks 只能从 Schema 枚举取值，channel 写前体差量，保留 evidence_refs 和 confidence_level。"
    "枚举仅表示该分子式存在唯一直接关系，须核对同式、同前体，不能作为母核判据。"
    "片间关系、路径、规则假设和有歧义的归属用完整 PeakAssignment。"
    "逐一核对强峰。分析用短句写区分依据、反例和不确定性，省略重复数值、峰清单及空字段。"
)


LAYOUT_INSTRUCTIONS = (
    "\n输出单行紧凑JSON。candidates是待检验的竞争假设。先按原始观测比较全部合格组合，"
    "若多个亚型与观测相容且无法区分，分别列为并列假设（最多3个），在unresolved写明无法区分的原因。"
    "缺少特异性不能成为只保留一个亚型的理由。无观测依据不凑数。"
    "逐一核对强峰。flags中direct_by_formula仅列同式同前体唯一的直接差量，不能用于区分母核。"
    "对选用的这些差量，peak_assignments先写合并项，按证据及置信度分组，禁止逐峰抄写ID。"
    '示例格式为{"direct_peaks":["峰ID","峰ID"],"channel":"前体差量","evidence_refs":["证据ID"],"confidence_level":"medium"}。'
    "程序逐峰还原全部ID。片间、多解、路径、规则归属另写完整PeakAssignment。"
    "各备选保留各自的实测依据、反证与不确定性，省略空字段及重复分析。"
)


def reply_schema(schema, by_formula=None):
    """In cache layout the per-formula allowlist travels in the verified user packet."""
    result = deepcopy(schema)
    definitions = result["$defs"]
    properties = definitions["PeakAssignment"]["properties"]
    options = []
    for formula, peaks in (by_formula if by_formula is not None else {None: None}).items():
        name = "DirectPeaks_" + formula if formula else "DirectPeaks"
        selector = dict(enum=peaks) if formula else dict(pattern="^p[0-9]+$")
        definitions[name] = dict(
            type="object", description=(f"仅供 formula_candidate_id={formula} 的直接前体差量" if formula
                                        else "仅限direct_by_formula中当前分子式下已核对的直接差量"),
            additionalProperties=False, required=["direct_peaks", "channel", "evidence_refs", "confidence_level"],
            properties={"direct_peaks": dict(type="array", items=dict(type="string", **selector),
                                             minItems=1, uniqueItems=True),
                        "channel": properties["channel"], "evidence_refs": properties["evidence_refs"],
                        "confidence_level": properties["confidence_level"]},
        )
        options.append({"$ref": "#/$defs/" + name})
    assignments = definitions["ScaffoldProposal"]["properties"]["peak_assignments"]
    assignments["items"] = {"anyOf": [*options, assignments["items"]]}
    if by_formula is None:
        assignments["description"] = (
            "同一候选的每条直接组成关系只写一次。direct_peaks已是完整归属，"
            "不得再逐峰复写同一关系或展开连续丢失串。独立的规则、片间关系、多解和路径证据须保留。"
        )
    return result


def _unique(rows, field):
    result = {}
    for row in rows:
        key = row[field]
        result[key] = row if key not in result else None
    return result


def visible_relations(packet):
    """Resolve a peak only when there is one explicit direct relation in its formula branch."""
    formulas = _unique(packet.get("formula_candidates", ()), "candidate_id")
    fragments = _unique(packet.get("fragments", ()), "candidate_id")
    observations = _unique(packet.get("observations", ()), "observation_id")
    peaks = _unique(packet.get("peaks", ()), "peak_id")
    default = packet.get("strict_relation_defaults", {}).get("precursor_hypothesis_id")
    obs_default = packet.get("observation_defaults", {}).get("precursor_hypothesis_id")
    rows = packet.get("strict_relations", ())
    direct = [r for r in rows if r.get("source_kind") == "precursor" and "from_fragment_id" in r
              and r["from_fragment_id"] is None]
    counts = Counter((r["formula_candidate_id"], r["assignment_fields"]["peak_id"]) for r in direct)
    losses = _unique(rows, "candidate_id")
    index = {}
    for row in direct:
        loss = row["candidate_id"]
        if not losses[loss]:
            continue
        fid = row["formula_candidate_id"]
        hypothesis = row.get("precursor_hypothesis_id", default)
        fragment = fragments.get(row["to_fragment_id"])
        obs = observations.get(row["observation_id"])
        if (not hypothesis or not formulas.get(fid) or formulas[fid].get("precursor_hypothesis_id") != hypothesis
                or not fragment or fragment["formula_candidate_id"] != fid
                or not obs or obs.get("precursor_hypothesis_id", obs_default) != hypothesis
                or "from_peak_id" not in obs or obs["from_peak_id"] is not None
                or obs["to_peak_id"] != fragment["peak_id"] or not peaks.get(fragment["peak_id"])):
            continue
        peak = fragment["peak_id"]
        fields = dict(peak_id=peak, loss_candidate_id=loss, fragment_candidate_id=row["to_fragment_id"],
                      loss_observation_id=row["observation_id"], explanation_basis="composition_relation",
                      region="unknown")
        # S1 names the primary branch fN and subsequent branches hK-fN.
        # Keep the prefix in the lookup key and require its actual precursor.
        formula_id = re.fullmatch(r"(?:(h[0-9]+)-)?f[0-9]+", fid)
        if (formula_id and (formula_id[1] or "h1") == hypothesis and re.fullmatch(r"p[0-9]+", peak)
                and counts[fid, peak] == 1 and fields == row.get("assignment_fields")):
            index[fid, peak] = fields
    return index


def eligible_peaks(packet):
    """Keep the formula scope and the original relation order in each advertised enum."""
    by_formula = {}
    try:
        relations = visible_relations(packet)
    except (KeyError, TypeError, AttributeError):
        # An incomplete packet must still be handled by the original S3 contract.
        return {}
    for formula, peak in relations:
        by_formula.setdefault(formula, []).append(peak)
    return by_formula


def expand_references(raw, source):
    """Expand before normal schema and chemical validation. Never override conflicting fields."""
    candidates = raw.get("candidates") if isinstance(raw, dict) else None
    if not isinstance(candidates, list):
        return 0
    index = None
    changes, expanded = [], 0
    for candidate in candidates:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("peak_assignments"), list):
            continue
        restored = []
        for item in candidate["peak_assignments"]:
            if not isinstance(item, dict) or "direct_peaks" not in item:
                restored.append(item)
                continue
            if set(item) != {"direct_peaks", "channel", "evidence_refs", "confidence_level"}:
                raise ValueError("直接差量简写字段缺失或混用完整归属、路径、规则字段")
            if index is None:
                index = visible_relations(recorded_request_payload(source))
            peaks = item["direct_peaks"]
            if (not isinstance(peaks, list) or not peaks or not all(isinstance(k, str) for k in peaks)
                    or len(set(peaks)) != len(peaks)):
                raise ValueError("直接差量简写必须给出非空、无重复的峰号数组")
            shared = {k: v for k, v in item.items() if k != "direct_peaks"}
            for peak in peaks:
                key = candidate.get("formula_candidate_id"), peak
                if key not in index:
                    raise ValueError("直接差量未唯一绑定本次可见分子式、前体、目标峰及丢失关系")
                restored.append(dict(index[key], **shared))
                expanded += 1
        changes.append((candidate, restored))
    for candidate, restored in changes:
        candidate["peak_assignments"] = restored
    return expanded
