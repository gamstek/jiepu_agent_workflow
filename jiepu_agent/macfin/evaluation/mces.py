"""Unweighted heavy-atom MCES edge distance, separate from exact identity."""
import time
from collections import Counter


VERSION = "rdkit-rascal-unweighted-mces-1"
OPTIONS = dict(ignoreBondOrders=True, ignoreAtomAromaticity=True,
    similarityThreshold=0.0, completeAromaticRings=False, completeSmallestRings=False,
    ringMatchesRingOnly=False, singleLargestFrag=False, exactConnectionsMatch=False,
    minFragSize=-1, maxFragSeparation=-1, minCliqueSize=0, allBestMCESs=False,
    maxBondMatchPairs=1000, equivalentAtoms="")
SCOPE = ("原子按元素匹配，重原子边数不按键级加权；允许公共子图不连通；"
    "忽略芳香性、立体、氢数、同位素和形式电荷；孤立原子不计边。"
    "距离0只代表该宽松图口径一致，不替代严格结构同一性。"
    "未复现PPT原始评测脚本或myopic-mces。")

# These optional restrictions default to disabled. Older bindings without the
# feature can implement the requested unrestricted search without setting it.
# All other missing options remain errors; never silently accept new defaults.
ABSENT_DISABLED_RESTRICTIONS = {"completeSmallestRings": False, "exactConnectionsMatch": False}


def _configure_options(opts, requested):
    applied, notes, missing = {}, [], []
    for key, value in requested.items():
        if not hasattr(opts, key):
            if key in ABSENT_DISABLED_RESTRICTIONS and value is ABSENT_DISABLED_RESTRICTIONS[key]:
                notes.append(dict(option=key, requested=value,
                    handling="absent_disabled_restriction", reason="旧接口无此可选限制；本指标要求关闭该限制，不设置该属性"))
            else:
                missing.append(key)
            continue
        setattr(opts, key, value)
        applied[key] = value
    return applied, notes, missing


def _bond_labels(mol):
    return Counter(tuple(sorted((bond.GetBeginAtom().GetAtomicNum(), bond.GetEndAtom().GetAtomicNum())))
        for bond in mol.GetBonds())


def _heavy_graph(molecule):
    """Explicit element-only graph projection, without chemical bond labels.

    Do not let valence, hydrogen or aromatic bond representations influence a
    search whose declared metric deliberately discards those properties.
    """
    from rdkit import Chem
    source = Chem.RemoveAllHs(Chem.Mol(molecule))
    graph = Chem.RWMol()
    for atom in source.GetAtoms():
        node = Chem.Atom(atom.GetAtomicNum())
        node.SetNoImplicit(True)
        graph.AddAtom(node)
    for bond in source.GetBonds():
        graph.AddBond(bond.GetBeginAtomIdx(), bond.GetEndAtomIdx(), Chem.BondType.SINGLE)
    graph = graph.GetMol()
    graph.UpdatePropertyCache(strict=False)
    Chem.GetSymmSSSR(graph)
    return graph


def calculate_mces(prediction, reference, *, timeout=15):
    """Only a completed search is exact; a timed-out match gives an upper bound."""
    if timeout < 1:
        raise ValueError("MCES超时须为至少1秒的正整数")
    from rdkit import Chem, rdBase
    started = time.monotonic()
    base = dict(metric_version=VERSION, implementation="RDKit rdRascalMCES.FindMCES",
        rdkit_version=rdBase.rdkitVersion, scope=SCOPE, options=dict(OPTIONS, timeout=timeout),
        option_adapter_version="disabled-restrictions-compat-1", applied_options={}, compatibility_notes=[],
        distance=None, distance_upper_bound=None, common_edges=None,
        predicted_edges=None, reference_edges=None, exact=False)

    def done(status, reason, **values):
        return dict(base, **values, status=status, reason=reason, elapsed_seconds=round(time.monotonic() - started, 6))

    if prediction is None:
        return done("no_valid_prediction", "没有合法首选结构；距离留空，阈值命中按失败保留分母")
    if reference is None:
        return done("invalid_reference", "真实结构不可解析")
    a, b = _heavy_graph(prediction), _heavy_graph(reference)
    e1, e2 = a.GetNumBonds(), b.GetNumBonds()
    base.update(predicted_edges=e1, reference_edges=e2)
    # These shortcuts have an independent maximum-edge proof.
    if Chem.MolToSmiles(a) == Chem.MolToSmiles(b):
        return done("exact", "规范结构相同，公共边数达到双方全部边数", distance=0, common_edges=e1, exact=True)
    if not (_bond_labels(a) & _bond_labels(b)):
        return done("exact", "不存在元素类型兼容的公共边", distance=e1 + e2, common_edges=0, exact=True)
    if min(e1, e2) == 1:
        return done("exact", "较小图只有一条边且存在兼容边，公共边数达到可行上限", distance=e1 + e2 - 2, common_edges=1, exact=True)
    try:
        from rdkit.Chem import rdRascalMCES
        opts = rdRascalMCES.RascalOptions()
        applied, notes, missing = _configure_options(opts, base["options"])
        base.update(applied_options=applied, compatibility_notes=notes)
        if missing:
            return done("unavailable", "当前RDKit缺少必要MCES选项" + ",".join(missing) + "；请使用支持这些选项的版本")
        results = rdRascalMCES.FindMCES(a, b, opts)
    except (ImportError, AttributeError) as exc:
        return done("unavailable", str(exc))
    except Exception as exc:
        # Native search failure must not prevent the four other metrics.
        return done("error", type(exc).__name__ + ": " + str(exc))
    if not results:
        return done("no_result", "搜索未返回公共子图，可能达到资源限制；不能擅自视为公共边数0")
    match = max(results, key=lambda result: len(result.bondMatches()))
    common = len(match.bondMatches())
    if common > min(e1, e2):
        return done("error", "公共边数超出输入边数")
    distance = e1 + e2 - 2 * common
    if any(result.timedOut for result in results):
        return done("timeout", "搜索超时，当前匹配仅给出距离上界，不记为精确距离",
            common_edges=common, distance_upper_bound=distance)
    return done("exact", "最大公共边子图搜索完成", distance=distance, common_edges=common, exact=True)


def summarize_mces(rows):
    results = [row["mces"] for row in rows]
    statuses = Counter(r["status"] for r in results)
    distances = [r["distance"] for r in results if r["exact"]]
    total = len(results)
    unresolved = sum(r["status"] not in ("exact", "no_valid_prediction") for r in results)
    complete = unresolved == 0

    def metric(count):
        return dict(count=count, total=total, pct=round(100 * count / total, 4) if total and complete else None)

    return dict(metric_version=VERSION, total=total, exact_count=len(distances),
        no_valid_prediction=statuses["no_valid_prediction"], unresolved=unresolved,
        statuses=dict(statuses), status="complete" if complete else "partial",
        bins={"le_4": metric(sum(d <= 4 for d in distances)),
            "gt_4_le_8": metric(sum(4 < d <= 8 for d in distances)),
            "gt_8": metric(sum(d > 8 for d in distances))},
        hit_le_4=metric(sum(d <= 4 for d in distances)), hit_le_8=metric(sum(d <= 8 for d in distances)),
        definition="d=|E预测|+|E真实|−2×|E最大公共边子图|", scope=SCOPE,
        denominator="全部选中运行；无有效预测不命中且距离留空；超时/不可用不补造距离，有待判时汇总百分比留空")
