"""
质谱确定性计算工具（注册为 agent 工具，数值计算禁止 LLM 心算）

逻辑复用 skills/msms-decode/scripts/ 下已验证的脚本：
  - calc_formula.py          精确质量 / ppm / 分子式枚举 / DBE
  - calc_isotope.py          理论同位素峰型
  - find_complementary_ions  互补离子对检测
  - match_neutral_loss       中性丢失匹配（Niessen 书附录A 中性丢失表）

每个工具返回 JSON 字符串，供 agent 直接引用；参数类型由
langchain convert_to_openai_tool 从签名自动生成 schema。
"""
import json
import os
import re
import sys
from typing import List, Optional, Union

_SCRIPTS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "skills", "msms-decode", "scripts",
)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from element_data import MASSES, ADDUCTS_POS, ADDUCTS_NEG  # noqa: E402
import calc_formula as _cf  # noqa: E402
import calc_isotope as _ci  # noqa: E402
import find_complementary_ions as _fci  # noqa: E402
import match_neutral_loss as _mnl  # noqa: E402


def _parse_formula(formula: str) -> dict:
    counts = _ci.parse_formula(formula)
    if not counts:
        raise ValueError(f"无法解析分子式: {formula}")
    return counts


def _to_float(value, name: str) -> float:
    """LLM 可能把数字参数传成字符串（如 "459.0922"），统一转 float，避免 str - float 崩溃。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError(f"参数 {name} 必须是数字，收到: {value!r}")


def _to_int(value, name: str) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        raise ValueError(f"参数 {name} 必须是整数，收到: {value!r}")


def calc_exact_mass(formula: str) -> str:
    """计算分子式的单同位素精确质量与 DBE（环加双键数）。

    当需要分子式的理论精确质量或 RDBE 时调用，禁止心算。

    Args:
        formula: 分子式字符串，如 "C22H18O11"

    Returns:
        JSON: {"formula", "exact_mass", "dbe", "n_atoms"}
    """
    counts = _parse_formula(formula)
    exact = _cf.calc_exact_mass(counts)
    return json.dumps({
        "formula": formula,
        "exact_mass": round(exact, 5),
        "dbe": round(_cf.calc_dbe(counts), 2),
        "n_atoms": sum(counts.values()),
    }, ensure_ascii=False)


def calc_ppm(measured_mz: float, formula: str, adduct: str = "[M+H]+") -> str:
    """计算实测 m/z 相对分子式理论 m/z 的质量偏差（ppm）。

    当需要核对实测离子 m/z 与候选分子式是否吻合时调用，禁止心算。
    理论 m/z = 中性精确质量 + 加合物质量位移（含电子质量修正）。

    Args:
        measured_mz: 实测离子 m/z
        formula: 候选分子式，如 "C22H18O11"
        adduct: 加合物类型，正模式 [M+H]+/[M+Na]+/[M+NH4]+/[M+K]+，负模式 [M-H]-/[M+HCOO]-/[M+Cl]-

    Returns:
        JSON: {"formula", "adduct", "exact_mass", "theoretical_mz", "measured_mz", "ppm"}
    """
    measured_mz = _to_float(measured_mz, "measured_mz")
    counts = _parse_formula(formula)
    exact = _cf.calc_exact_mass(counts)
    shift = ADDUCTS_POS.get(adduct, ADDUCTS_NEG.get(adduct, 0.0))
    theoretical = exact + shift
    ppm = abs(measured_mz - theoretical) / theoretical * 1e6
    return json.dumps({
        "formula": formula,
        "adduct": adduct,
        "exact_mass": round(exact, 5),
        "theoretical_mz": round(theoretical, 5),
        "measured_mz": round(measured_mz, 5),
        "ppm": round(ppm, 2),
    }, ensure_ascii=False)


def enumerate_formulas(
    neutral_mass: float,
    ppm_tol: float = 5.0,
    elements: str = "CHNOPS",
    max_atoms: int = 60,
    min_dbe: float = -2.0,
    max_dbe: float = 50.0,
) -> str:
    """由中性分子精确质量枚举候选分子式（ppm 容差 + DBE 约束）。

    当拿到中性质量需要候选分子式清单时调用，禁止 LLM 自行枚举。

    Args:
        neutral_mass: 中性分子精确质量 Da（加合物换算后的 M）
        ppm_tol: 质量容差 ppm，默认 5
        elements: 考虑的元素集合，如 "CHNOPS" 或 "CHNOPSClBr"
        max_atoms: 单元素最大原子数
        min_dbe: 最小 DBE
        max_dbe: 最大 DBE

    Returns:
        JSON: {"count", "candidates": [{formula, exact_mass, ppm, dbe, n_atoms}]}
    """
    neutral_mass = _to_float(neutral_mass, "neutral_mass")
    ppm_tol = _to_float(ppm_tol, "ppm_tol")
    max_atoms = _to_int(max_atoms, "max_atoms")
    min_dbe = _to_float(min_dbe, "min_dbe")
    max_dbe = _to_float(max_dbe, "max_dbe")
    elem_list = [elements[i:i + 2] if elements[i:i + 2] in MASSES else elements[i]
                 for i in range(len(elements))]
    hits = _cf.enumerate_formulas(
        neutral_mass, elements=elem_list, ppm_tol=ppm_tol,
        max_atoms=max_atoms, min_dbe=min_dbe, max_dbe=max_dbe,
    )
    return json.dumps({"count": len(hits), "candidates": hits}, ensure_ascii=False)


def calc_isotope_pattern(formula: str, top: int = 5) -> str:
    """计算分子式的理论同位素峰型（M, M+1, M+2...相对丰度）。

    当需要核对实测同位素峰形（M+1/M+2 相对强度）与分子式是否吻合时调用。

    Args:
        formula: 分子式字符串，如 "C9H10O4"
        top: 返回峰数

    Returns:
        JSON: {"formula", "monoisotopic_mass", "peaks": [[m/z, 相对丰度], ...]}
    """
    top = _to_int(top, "top")
    counts = _parse_formula(formula)
    pattern = _ci.calc_isotope_pattern(counts)[: max(1, top)]
    return json.dumps({
        "formula": formula,
        "monoisotopic_mass": round(_ci.calc_monoisotopic_mass(counts), 5),
        "peaks": [[round(float(m), 5), round(float(a), 4)] for m, a in pattern],
    }, ensure_ascii=False)


def find_complementary_ions(
    precursor_mz: float,
    fragments: str,
    tolerance_da: float = 0.01,
) -> str:
    """在碎片列表中检测互补离子对（mz_a + mz_b ≈ precursor±1）与直接裂解对。

    当需要从碎片峰识别互补离子/直接裂解关系（Niessen 互补离子规则）时调用。

    Args:
        precursor_mz: 母离子 m/z（如 [M+H]+）
        fragments: 碎片 m/z 列表，逗号分隔，如 "139.039,151.039,153.018"
        tolerance_da: 和容差 Da

    Returns:
        JSON: {"complementary": [...], "direct_cleavage": [...], "loss_chain": [...]}
    """
    precursor_mz = _to_float(precursor_mz, "precursor_mz")
    tolerance_da = _to_float(tolerance_da, "tolerance_da")
    frag_list = [float(x.strip()) for x in str(fragments).split(",") if x.strip()]
    if not frag_list:
        raise ValueError("fragments 不能为空，请用逗号分隔多个 m/z")
    result = _fci.find_pairs(precursor_mz, frag_list, tol_da=tolerance_da)
    return json.dumps(result, ensure_ascii=False)


def match_neutral_loss(delta_mass: float, tolerance_mda: float = 5.0) -> str:
    """将质量差（Da）匹配到已知中性丢失（Niessen 附录A 中性丢失表）。

    当需要解释"母离子与碎片 / 碎片与碎片"之间的质量差对应什么中性丢失时调用。
    常见: 18.0106=H2O, 43.9898=CO2, 44.0262=CH3CHO, 58.0419=C3H6O(麦氏重排)。

    Args:
        delta_mass: 质量差 Da（正数，如 459.0922 - 441.0816 = 18.0106）
        tolerance_mda: 容差 mDa

    Returns:
        JSON: {"delta_mass", "matches": [{mass, neutral_loss, interpretation}]}
    """
    delta_mass = _to_float(delta_mass, "delta_mass")
    tolerance_mda = _to_float(tolerance_mda, "tolerance_mda")
    matches = _mnl.match_loss(delta_mass, tol_mda=tolerance_mda)
    return json.dumps({
        "delta_mass": round(delta_mass, 5),
        "tolerance_mda": tolerance_mda,
        "matches": matches,
    }, ensure_ascii=False)


# —— 结构假设裁决（对抗模型"先入为主"） ——
#
# 规则来源：黄酮/糖苷类 MS/MS 解析经典判据（Niessen 等）：
#   - 黄酮类苷元 C15 骨架 DBE 范围：黄酮/黄酮醇/异黄酮/查尔酮 10-11，
#     黄烷酮/黄烷-3-醇 9-10，花青素 10-12；DBE 不在范围内 → 硬否决
#   - C-糖苷特征：无完整糖基丢失，代之以 30/48/58/90/120 系列连续丢失
#     （糖环跨环裂解），其中 [M+H-120]+ 最具诊断性
#   - O-糖苷特征：完整糖基丢失（己糖 162.053 / 戊糖 132.042 / 脱氧己糖 146.058）
#     得到苷元离子
#   - 黄酮 RDA：A 环离子 m/z 153.019 / 137.024 / 165.019 / 121.029（随羟基数）
_SUGAR_NEUTRAL_LOSS = {
    "hexose": 162.052824,      # C6H10O5
    "pentose": 132.042259,     # C5H8O4
    "deoxyhexose": 146.057909, # C6H10O4（鼠李糖）
}
_C_GLYCOSIDE_LOSSES = {30.0106, 48.0211, 58.0419, 90.0317, 120.0423}
# 黄酮 RDA A 环特征离子（[M+H]+）。只保留较特异的离子：153.019/137.024/165.019/121.029；
# 135.045/149.06 等通用芳香碎片（几乎所有谱图都有）不作为证据，避免误报
_A_RING_IONS = [153.0188, 137.0239, 165.0188, 121.0290]

# 骨架类别 → (aglycone DBE 范围, 糖类型)。糖=None 表示非糖苷候选（苷元=整分子）
_HYPOTHESIS_DB = {
    "flavone":         {"dbe_range": (10, 11), "sugar": None},
    "flavonol":        {"dbe_range": (10, 11), "sugar": None},
    "isoflavone":      {"dbe_range": (10, 11), "sugar": None},
    "chalcone":        {"dbe_range": (10, 11), "sugar": None},
    "flavanone":       {"dbe_range": (9, 10), "sugar": None},
    "flavan-3-ol":     {"dbe_range": (9, 10), "sugar": None},
    "anthocyanidin":   {"dbe_range": (10, 12), "sugar": None},
    "flavone-C-glycoside": {"dbe_range": (10, 11), "sugar": "hexose"},
    "flavone-O-glycoside": {"dbe_range": (10, 11), "sugar": "any"},
    "terpenoid":       {"dbe_range": (1, 8), "sugar": None},
}

# 黄酮类苷元必须是 C15 骨架（C6-C3-C6）；C!=15 的候选（如 C20 或含 N 凑数公式）一律否决
_FLAVONOID_C = 15

# ---- 打分碎片表数字化（skills/polyphenol-class-scoring-ms2/rules S4-S13 → JSON）----
# 结构: {类名: {table: "S4", channels: {通道名: {化合物: {mz, intensity}}}}}
# 生成脚本: /tmp/extract_scoring_tables.py（解析 6 个 rules/*.md 表格，双块表按第二个
# "碎片通道" header 切换化合物列，同通道跨块合并）
_SCORING_TABLES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scoring_tables.json")
try:
    with open(_SCORING_TABLES_PATH, encoding="utf-8") as _stf:
        _SCORING_TABLES = json.load(_stf)
except Exception:
    _SCORING_TABLES = {}

# 候选类别名 → 打分表类名（无表条目：chalcone/糖苷/萜类不做通道比对，仅 DBE/丢失检查）
_CLASS_TO_TABLE = {
    "flavone": "flavone", "flavonol": "flavonol", "isoflavone": "isoflavone",
    "flavanone": "flavanone", "flavan-3-ol": "flavanol", "anthocyanidin": "anthocyanin",
}
# 母离子通道（[M+H]+ / [M-H]- / [M]+ 等，无丢失）：其 m/z 即苷元母离子，不是碎片证据，
# 不参与通道命中与跨类专属判定（否则同 m/z 异构体如 apigenin/genistein 会互相误判）
_MOTHER_CHANNEL_RE = re.compile(r"^\[M[+-]?H?\]\s*[+\-]?$")


def _intensity_plausible(obs_int, table_int) -> bool:
    """强度合理性：存在性模式全过；强度模式要求谱峰成比例且表通道本身可信。

    防误判规则：
      - 表强度 <5% 的弱通道不构成判别证据（anthocyanin 0,2A+ 149.0237 表 3%，
        噪声峰 3% 撞上也应忽略）
      - 表值 100% 的通道要求谱峰成比例（≥10%），低频通道容忍噪声
      - 保留真实弱诊断峰（如 luteolin 1,3B+ 135.0441 谱 4% vs 表 19%）
    """
    if obs_int is None:
        return True
    if table_int < 5.0:
        return False
    return obs_int >= 3.0 and obs_int >= table_int * 0.1


def _parse_peaks(peaks: str) -> List[tuple]:
    """解析谱峰表 "m/z:强度,m/z (强度),..." → [(mz, intensity)]；无强度时强度=None。

    兼容两种抄录格式：CSV 的 "271.0606:100" 与论文表的 "271.0606 (100)"。
    """
    out = []
    for part in str(peaks).split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^([0-9]+(?:\.[0-9]+)?)", part)
        if not m:
            continue
        mz = float(m.group(1))
        rest = part[m.end():].strip()
        intensity = None
        mi = re.match(r"^(?::|\(|\s)?\s*([0-9]+(?:\.[0-9]+)?)\s*\)?\s*%?", rest)
        if mi:
            intensity = float(mi.group(1))
        out.append((mz, intensity))
    return out


def _channel_polarity(ch: str) -> str:
    """从通道名推断极性：以最后一个 +/- 标记为准。
    [M-H2O-CO+H]+ → +；1,3A- -CO2 → -（继承 1,3A- 的负号）；0,2B+ → +。
    """
    for mark in reversed(ch):
        if mark in ("+", "⁺"):  # + 或上标 ⁺
            return "+"
        if mark in ("-", "−", "⁻"):  # - 或全角 − 或上标 ⁻
            return "-"
    return "+"


def _tol_mda(mz: float, ppm_tol: float) -> float:
    """ppm 容差换算为 mDa，下限 5 mDa（小分子 ppm 换算过紧会误拒绝）。"""
    return max(5.0, ppm_tol * mz / 1e6 * 1000)


def _match_scoring_channels(table_cls: str, frag_peaks: List[tuple],
                            adduct: str, ppm_tol: float) -> tuple:
    """打分表逐通道比对（裁决器数字化核心）。

    峰优先归本类：谱峰先与候选类自身通道最近匹配（own_hit 占用），剩余强峰再查
    他类专属通道——防止 121.0285/121.0286 这类跨表同 m/z 通道互相误判。

    返回 (hits, exclusive):
      hits: [{channel, compound, table_mz, table_int, obs_mz, obs_int}] 本类通道命中
      exclusive: [{channel, source_class, compound, obs_mz, obs_int}]
                 谱中未归本类的峰命中他类通道（该峰是另一类的指纹 → 反证本类）
    """
    tbl = _SCORING_TABLES.get(table_cls, {})
    channels = tbl.get("channels", {})
    want = "-" if adduct.endswith("-") else "+"
    hits, own_hit = [], set()
    for ch, comp_entries in channels.items():
        if _channel_polarity(ch) != want:
            continue  # 极性校验：负离子专属通道（0,3B- 133.0294 等）在正离子谱不可用
        if _MOTHER_CHANNEL_RE.match(ch):
            continue
        for comp, v in comp_entries.items():
            tol = _tol_mda(v["mz"], ppm_tol)
            best = None
            for idx, (obs_mz, obs_int) in enumerate(frag_peaks):
                if not _intensity_plausible(obs_int, v["intensity"]):
                    continue
                d = abs(obs_mz - v["mz"]) * 1000
                if d <= tol and (best is None or d < best[0]):
                    best = (d, idx)
            if best:
                idx = best[1]
                obs_mz, obs_int = frag_peaks[idx]
                own_hit.add(idx)
                hits.append({
                    "channel": ch, "compound": comp,
                    "table_mz": v["mz"], "table_int": v["intensity"],
                    "obs_mz": round(obs_mz, 4), "obs_int": obs_int,
                })
    exclusive = []
    for other, tbl_o in _SCORING_TABLES.items():
        if other == table_cls:
            continue
        for ch, comp_entries in tbl_o.get("channels", {}).items():
            if ch in channels or _MOTHER_CHANNEL_RE.match(ch):
                continue  # 共享通道（1,3A+ 等）不构成判别性；母离子通道不跨类判定
            if _channel_polarity(ch) != want:
                continue
            for comp, v in comp_entries.items():
                tol = _tol_mda(v["mz"], ppm_tol)
                for idx, (obs_mz, obs_int) in enumerate(frag_peaks):
                    if idx in own_hit:
                        continue  # 该峰已归本类通道，不重复用作他类证据
                    if abs(obs_mz - v["mz"]) * 1000 <= tol and _intensity_plausible(obs_int, v["intensity"]):
                        exclusive.append({
                            "channel": ch, "source_class": other, "compound": comp,
                            "table_mz": v["mz"],
                            "obs_mz": round(obs_mz, 4), "obs_int": obs_int,
                        })
                        break
    # 同峰多条目 → 只保留表值 m/z 最近的一条（215.0695 同时撞 isoflavone [M-2CO+H]+
    # 215.0705 与 anthocyanin [M-2CO]+ 215.0707 时，只报最近归属）
    best_per_peak = {}
    for e in exclusive:
        key = round(e["obs_mz"], 4)
        prev = best_per_peak.get(key)
        if prev is None or abs(e["obs_mz"] - e["table_mz"]) < abs(prev["obs_mz"] - prev["table_mz"]):
            best_per_peak[key] = e
    return hits, sorted(best_per_peak.values(), key=lambda x: x["obs_mz"])


def _neutral_mass(measured_mz: float, adduct: str) -> float:
    shift = ADDUCTS_POS.get(adduct, ADDUCTS_NEG.get(adduct, 0.0))
    return measured_mz - shift


def _has_fragment(target_mz: float, frags: List[float], tol_mda: float = 10.0) -> bool:
    return any(abs(f - target_mz) * 1000 <= tol_mda for f in frags)


def _formula_hits(neutral_mass: float, ppm_tol: float) -> List[dict]:
    """枚举中性质量的候选分子式（CHON，宽容差 DBE），过滤化学荒谬的组合。

    纯数学枚举会产出 C3H18O10N15、CH6N29 这类 N 超载凑数公式：
    滤掉 N>C 或 N>4（天然产物骨架极少超过 4 个 N）或无 O 的组合。
    """
    hits = _cf.enumerate_formulas(
        neutral_mass, elements=["C", "H", "O", "N"],
        ppm_tol=ppm_tol, max_atoms=50, min_dbe=-2.0, max_dbe=30.0,
    )
    clean = []
    for h in hits:
        counts = h.get("counts") or {}
        c, n, o = int(counts.get("C", 0)), int(counts.get("N", 0)), int(counts.get("O", 0))
        if n > 4:
            continue  # 天然产物骨架极少超过 4 个 N（C18H12N14 等配体公式直接排除）
        if o < 1 and n == 0:
            continue  # 纯烃在天然产物解析语境无意义（此处目标类别均含 O）
        clean.append(h)
    return clean


def _c15_dbe_hits(neutral_mass: float, ppm_tol: float, dbe_min: float, dbe_max: float) -> tuple:
    """黄酮类苷元检查：候选必须 C15 骨架且 DBE 在类别范围。

    返回 (wide=全部候选, narrow=C15+DBE 范围内的候选)。wide 为空 → 质量
    无法匹配；wide 非空而 narrow 为空 → 有候选但都不是 C15 黄酮苷元 → 硬否决。
    """
    wide = _formula_hits(neutral_mass, ppm_tol)
    c15_any = [
        h for h in wide
        if int((h.get("counts") or {}).get("C", 0)) == _FLAVONOID_C
    ]
    narrow = [
        h for h in c15_any
        if dbe_min <= float(h.get("dbe", 0)) <= dbe_max
    ]
    return wide, c15_any, narrow


def evaluate_structure_hypotheses(
    precursor_mz: float,
    fragments: str,
    adduct: str = "[M+H]+",
    candidates: str = "flavone,flavonol,flavanone,isoflavone,chalcone,flavan-3-ol,anthocyanidin,flavone-C-glycoside,flavone-O-glycoside,terpenoid",
    ppm_tol: float = 5.0,
    peaks: str = "",
) -> str:
    """对候选结构类别做客观裁决，返回裁决表（DBE + 诊断离子/丢失 + 打分表逐通道比对）。

    当面对多个候选骨架（如黄酮、黄烷醇、糖苷、萜类）需要裁决时调用：把所有
    候选一次性交给本工具，拿到客观表格后直接引用，**禁止逐个假设反复心算
    验算**。DBE 不在类别范围 = 硬否决；已否决的类别不要再验证。

    黄酮家族候选（flavone/flavonol/isoflavone/flavanone/flavan-3-ol/anthocyanidin）
    额外做打分表（S4-S13）逐通道程序化比对：通道存在性 + 极性校验（带 − 上标的
    负离子通道在正离子谱自动失效）+ 相对强度对照，并审计他类专属通道反证。

    Args:
        precursor_mz: 实测母离子 m/z（如 425.1436）
        fragments: 碎片 m/z 列表，逗号分隔（可从谱图直接抄录）
        adduct: 加合物类型，如 [M+H]+
        candidates: 候选骨架类别，逗号分隔。支持：flavone, flavonol,
            flavanone, isoflavone, chalcone, flavan-3-ol, anthocyanidin,
            flavone-C-glycoside, flavone-O-glycoside, terpenoid
        ppm_tol: 分子式枚举质量容差 ppm
        peaks: 谱峰表 "m/z:强度,m/z (强度),..."（可选）。提供后可做强度比对照
            与 ≥5% 未解释强峰审计；缺省时仅做存在性比对

    Returns:
        JSON: {"precursor_neutral_mass", "peak_audit", "candidates": [{
            name, checks: [{check, detail, evidence: support/reject/neutral}],
            verdict: SUPPORT/WEAK/NEUTRAL/REJECT, confidence}]}
    """
    precursor_mz = _to_float(precursor_mz, "precursor_mz")
    ppm_tol = _to_float(ppm_tol, "ppm_tol")
    frag_list = [float(x.strip()) for x in str(fragments).split(",") if x.strip()]
    if not frag_list:
        raise ValueError("fragments 不能为空，请用逗号分隔多个 m/z")
    frag_peaks = _parse_peaks(peaks) if str(peaks).strip() else [(mz, None) for mz in frag_list]
    # 母离子峰排除：与 precursor 同 m/z 的峰是母离子（存活峰），不是碎片——
    # 否则会撞上他类"失水/失CO"通道（如 flavanone 表 [M-H2O+H]+ 271.0609 撞 genistein 母离子 271.0591）
    _tol_precursor = _tol_mda(precursor_mz, ppm_tol)
    frag_peaks = [(mz, i) for mz, i in frag_peaks if abs(mz - precursor_mz) * 1000 > _tol_precursor]
    if not frag_peaks:
        frag_peaks = [(mz, None) for mz in frag_list]  # 全为母离子峰时退回存在性模式

    m_neutral = _neutral_mass(precursor_mz, adduct)
    known = {name: meta for name, meta in _HYPOTHESIS_DB.items()}
    requested = [c.strip() for c in str(candidates).split(",") if c.strip()]
    unknown = [c for c in requested if c not in known]
    if unknown:
        raise ValueError(
            f"不支持的候选类别: {', '.join(unknown)}；支持: {', '.join(sorted(known))}"
        )

    results = []
    for name in requested:
        meta = known[name]
        checks = []
        dbe_min, dbe_max = meta["dbe_range"]

        if name == "flavone-C-glycoside":
            # C-糖苷：无完整糖基丢失，代之以糖环跨环裂解系列（30/48/58/90/120）
            sugar_mass = _SUGAR_NEUTRAL_LOSS["hexose"]
            aglycone_mass = m_neutral - sugar_mass
            wide, c15_any, narrow = _c15_dbe_hits(aglycone_mass, ppm_tol, dbe_min, dbe_max)
            if not wide:
                checks.append({"check": "aglycone_c15", "detail": "按己糖拆分后苷元质量无法匹配任何 CHON 分子式", "evidence": "reject"})
            elif not narrow:
                if c15_any:
                    sample = ", ".join(f"{h['formula']}(DBE={h['dbe']})" for h in c15_any[:3])
                    checks.append({"check": "aglycone_c15", "detail": f"拆分出 C15 候选 {sample} 但 DBE 均不在 [{dbe_min},{dbe_max}]——非黄酮苷元", "evidence": "reject"})
                else:
                    sample = ", ".join(f"{h['formula']}(DBE={h['dbe']})" for h in wide[:3])
                    checks.append({"check": "aglycone_c15", "detail": f"拆分后候选 {sample} 均非 C15 黄酮苷元——按己糖拆分不成立", "evidence": "reject"})
            else:
                checks.append({"check": "aglycone_c15", "detail": f"拆分出 C15 苷元（如 {narrow[0]['formula']}，DBE={narrow[0]['dbe']}）", "evidence": "support"})
            found_losses = []
            for loss in sorted(_C_GLYCOSIDE_LOSSES):
                if _has_fragment(precursor_mz - loss, frag_list):
                    found_losses.append(round(loss, 4))
            if found_losses:
                checks.append({"check": "c_glycoside_series", "detail": f"检出糖环跨环丢失系列 {found_losses}（-120 最具诊断性；注意其也可能是其他 C6H8O2 类丢失）", "evidence": "support"})
            else:
                checks.append({"check": "c_glycoside_series", "detail": "未检出 30/48/58/90/120 跨环丢失系列", "evidence": "neutral"})
            if _has_fragment(precursor_mz - sugar_mass, frag_list):
                checks.append({"check": "intact_sugar_loss", "detail": "检出完整己糖丢失——与 C-糖苷矛盾（C-糖苷不应裂出完整糖基）", "evidence": "reject"})

        elif name == "flavone-O-glycoside":
            sugar_found = None
            for sugar, sugar_mass in sorted(_SUGAR_NEUTRAL_LOSS.items()):
                if _has_fragment(precursor_mz - sugar_mass, frag_list):
                    sugar_found = (sugar, sugar_mass)
                    break
            if sugar_found:
                sugar, sugar_mass = sugar_found
                aglycone_mass = m_neutral - sugar_mass
                wide, c15_any, narrow = _c15_dbe_hits(aglycone_mass, ppm_tol, dbe_min, dbe_max)
                detail = f"检出完整{sugar}丢失 → 苷元离子 m/z {round(precursor_mz - sugar_mass, 4)}"
                if narrow:
                    checks.append({"check": "glycosyl_loss", "detail": f"{detail}，且苷元为 C15（如 {narrow[0]['formula']}）——典型 O-糖苷 ✓", "evidence": "support"})
                else:
                    sample = ", ".join(f"{h['formula']}(DBE={h['dbe']})" for h in wide[:3]) if wide else "无"
                    checks.append({"check": "glycosyl_loss", "detail": f"{detail}，但拆分后候选 {sample} 均非 C15 黄酮苷元", "evidence": "reject"})
            else:
                # 无完整糖基丢失时，仍检查"按各糖拆分能否得到 C15 苷元"
                for sugar, sugar_mass in sorted(_SUGAR_NEUTRAL_LOSS.items()):
                    wide, c15_any, narrow = _c15_dbe_hits(m_neutral - sugar_mass, ppm_tol, dbe_min, dbe_max)
                    if narrow:
                        checks.append({"check": "aglycone_c15", "detail": f"未检出糖基丢失峰，但按{sugar}拆分可得 C15 苷元（{narrow[0]['formula']}，DBE={narrow[0]['dbe']}）——苷元离子应存在而未检出，弱支持", "evidence": "weak"})
                        break
                else:
                    checks.append({"check": "glycosyl_loss", "detail": "未检出任何完整糖基丢失（162/132/146），且按各糖拆分均无 C15 苷元——O-糖苷不成立", "evidence": "reject"})

        elif name == "terpenoid":
            wide = _formula_hits(m_neutral, ppm_tol)
            narrow = [h for h in wide if dbe_min <= float(h.get("dbe", 0)) <= dbe_max]
            if not wide:
                checks.append({"check": "parent_dbe", "detail": "母离子质量无法匹配任何 CHON 分子式", "evidence": "reject"})
            elif narrow:
                checks.append({"check": "parent_dbe", "detail": f"母分子存在 DBE∈[{dbe_min},{dbe_max}] 候选（如 {narrow[0]['formula']}，DBE={narrow[0]['dbe']}）——符合非共轭萜类特征", "evidence": "support"})
            else:
                sample = ", ".join(f"{h['formula']}(DBE={h['dbe']})" for h in wide[:3])
                checks.append({"check": "parent_dbe", "detail": f"母分子候选 {sample} 的 DBE 均高于 8——芳香稠环/共轭体系，非典型萜类", "evidence": "reject"})
            rda = [x for x in _A_RING_IONS if _has_fragment(x, frag_list)]
            if rda:
                checks.append({"check": "rda_ions", "detail": f"检出黄酮 RDA A 环特征离子 {[round(x, 3) for x in rda]}——与萜类矛盾", "evidence": "reject"})
            else:
                checks.append({"check": "rda_ions", "detail": "未检出黄酮 RDA A 环特征离子（153.019/137.024/165.019/121.029）", "evidence": "neutral"})

        else:
            # 黄酮家族（非糖苷）：苷元 = 母分子，必须 C15 骨架
            wide, c15_any, narrow = _c15_dbe_hits(m_neutral, ppm_tol, dbe_min, dbe_max)
            if not wide:
                checks.append({"check": "aglycone_c15", "detail": "母分子质量无法匹配任何 CHON 分子式", "evidence": "reject"})
            elif not narrow:
                if c15_any:
                    sample = ", ".join(f"{h['formula']}(DBE={h['dbe']})" for h in c15_any[:3])
                    checks.append({"check": "aglycone_c15", "detail": f"C15 候选 {sample} 的 DBE 均不在 [{dbe_min},{dbe_max}]——硬否决", "evidence": "reject"})
                else:
                    sample = ", ".join(f"{h['formula']}(DBE={h['dbe']})" for h in wide[:3])
                    checks.append({"check": "aglycone_c15", "detail": f"候选 {sample} 均非 C15 骨架——黄酮苷元必须是 C15（C6-C3-C6），硬否决", "evidence": "reject"})
            else:
                checks.append({"check": "aglycone_c15", "detail": f"母分子存在 C15 候选（如 {narrow[0]['formula']}，DBE={narrow[0]['dbe']}∈[{dbe_min},{dbe_max}]）", "evidence": "support", "weight": "weak"})
            rda = [x for x in _A_RING_IONS if _has_fragment(x, frag_list)]
            if rda:
                checks.append({"check": "rda_ions", "detail": f"检出 RDA A 环特征离子 {[round(x, 3) for x in rda]}", "evidence": "support", "weight": "weak"})
            else:
                checks.append({"check": "rda_ions", "detail": "未检出经典 RDA A 环离子（可能羟基取代模式不同）", "evidence": "neutral", "weight": "weak"})
            # 糖基丢失存在 → 反而说明可能是糖苷而非裸苷元
            sugar_losses_found = [s for s, m in _SUGAR_NEUTRAL_LOSS.items() if _has_fragment(precursor_mz - m, frag_list)]
            if sugar_losses_found:
                checks.append({"check": "sugar_loss", "detail": f"检出完整糖基丢失（{', '.join(sugar_losses_found)}）——提示存在糖苷结构", "evidence": "reject"})
            # 打分表逐通道程序化比对（裁决器数字化）：存在性 + 极性 + 强度比 + 他类专属反证
            table_cls = _CLASS_TO_TABLE.get(name)
            if table_cls:
                hits, excl = _match_scoring_channels(table_cls, frag_peaks, adduct, ppm_tol)
                tbl_label = _SCORING_TABLES.get(table_cls, {}).get("table", "?")
                # 专属通道 = 通道名不出现在任何其他类表（isoflavone 的 [M-2CO+H]+、
                # flavone 的 1,3B+ 是类别判别指纹）；共享通道（1,3A+ 等）只证明"黄酮"
                all_other_channels = set()
                for oc, otbl in _SCORING_TABLES.items():
                    if oc != table_cls:
                        all_other_channels |= set(otbl.get("channels", {}))
                own_excl = [h for h in hits if h["channel"] not in all_other_channels]
                excl_ids = {h["channel"] for h in own_excl}
                if hits:
                    parts = []
                    for h in (own_excl + [h for h in hits if h["channel"] not in excl_ids])[:6]:
                        tag = "[专属]" if h["channel"] in excl_ids else ""
                        int_part = ""
                        if h["obs_int"] is not None:
                            dev = abs(h["obs_int"] - h["table_int"])
                            if h["obs_int"] >= 5.0 and dev > max(5.0, h["table_int"] * 1.5):
                                int_part = f"，谱强度 {h['obs_int']:.0f}% ⚠偏离表 {h['table_int']}%"
                            else:
                                int_part = f"，谱强度 {h['obs_int']:.0f}%≈表 {h['table_int']}%"
                        parts.append(f"{tag}{h['channel']} {h['table_mz']:.4f}（命中 {h['obs_mz']:.4f}{int_part}，{h['compound']}）")
                    detail = f"{table_cls} 打分表（{tbl_label}）通道命中 {len(hits)} 个：{'；'.join(parts)}"
                    # 同化合物 ≥2 通道命中 → 通道强度比对照（如 genistein I(215)/I(153)≈0.83）
                    by_comp = {}
                    for h in hits:
                        if h["obs_int"] is not None:
                            by_comp.setdefault(h["compound"], []).append(h)
                    for comp, hs in by_comp.items():
                        if len(hs) >= 2:
                            hs2 = sorted(hs, key=lambda x: x["table_int"], reverse=True)[:2]
                            a, b = hs2[0], hs2[1]
                            obs_ratio = a["obs_int"] / b["obs_int"]
                            tab_ratio = a["table_int"] / b["table_int"]
                            if tab_ratio > 0 and abs(obs_ratio / tab_ratio - 1) > 0.5:
                                detail += (f"；⚠{comp} 通道强度比 I({a['table_mz']:.0f})/I({b['table_mz']:.0f})"
                                           f"={obs_ratio:.2f} vs 表 {tab_ratio:.2f}，明显偏离")
                    checks.append({"check": "scoring_channels", "detail": detail,
                                   "evidence": "support" if own_excl else ("weak" if len(hits) >= 2 else "neutral"),
                                   "weight": "strong" if own_excl else "weak"})
                else:
                    checks.append({"check": "scoring_channels",
                                   "detail": f"{table_cls} 打分表（{tbl_label}）无任何碎片通道命中（容差 ppm_tol={ppm_tol}）",
                                   "evidence": "neutral", "weight": "weak"})
                if excl:
                    parts = [
                        f"{e['channel']} {e['obs_mz']:.4f}（{e['source_class']} 表 {e['compound']}"
                        + (f"，谱强度 {e['obs_int']:.0f}%" if e["obs_int"] is not None else "") + "）"
                        for e in excl[:4]
                    ]
                    checks.append({"check": "xclass_exclusive",
                                   "detail": f"谱检出他类专属通道（{name} 表无此通道）：{'；'.join(parts)}"
                                             f"——与 {name} 矛盾，应优先考虑 {sorted({e['source_class'] for e in excl})}",
                                   "evidence": "reject"})

        supports = sum(1 for c in checks if c["evidence"] == "support")
        rejects = sum(1 for c in checks if c["evidence"] == "reject")
        strong = sum(1 for c in checks if c.get("weight") == "strong")
        if rejects:
            verdict, confidence = "REJECT", 0.9
        elif name in _CLASS_TO_TABLE:
            # 有打分表的黄酮家族：类别支持必须来自专属通道命中（共享 RDA/1,3A 只证明"黄酮"）
            if strong >= 1:
                verdict, confidence = "SUPPORT", min(0.5 + 0.15 * strong, 0.9)
            elif supports >= 1:
                verdict, confidence = "WEAK", 0.4
            else:
                verdict, confidence = "NEUTRAL", 0.2
        elif supports >= 2:
            verdict, confidence = "SUPPORT", min(0.5 + 0.15 * supports, 0.9)
        elif supports == 1:
            verdict, confidence = "WEAK", 0.4
        else:
            verdict, confidence = "NEUTRAL", 0.2
        # chalcone 无打分表：C15+DBE+RDA 是黄酮家族通用证据，不构成查尔酮专属 → 最高 WEAK
        if name == "chalcone" and verdict == "SUPPORT":
            verdict, confidence = "WEAK", 0.4
        results.append({
            "name": name,
            "checks": checks,
            "verdict": verdict,
            "confidence": round(confidence, 2),
        })

    # 未解释强峰审计（≥5%）：强度足够的峰在候选类打分表任何通道（极性过滤后）均未命中
    # → 证据链缺口，模型必须给出归属或承认未解释（与判谱纪律 peak_audit 呼应）
    unexplained = []
    for obs_mz, obs_int in frag_peaks:
        if obs_int is None or obs_int < 5.0:
            continue
        hit_any = False
        for name in requested:
            tcls = _CLASS_TO_TABLE.get(name)
            if not tcls:
                continue
            tbl = _SCORING_TABLES.get(tcls, {})
            want = "-" if adduct.endswith("-") else "+"
            for ch, comp_entries in tbl.get("channels", {}).items():
                if _channel_polarity(ch) != want:
                    continue
                for v in comp_entries.values():
                    if abs(obs_mz - v["mz"]) * 1000 <= _tol_mda(v["mz"], ppm_tol):
                        hit_any = True
                        break
                if hit_any:
                    break
            if hit_any:
                break
        if not hit_any:
            unexplained.append({"mz": round(obs_mz, 4), "intensity": obs_int})

    return json.dumps({
        "precursor_neutral_mass": round(m_neutral, 5),
        "adduct": adduct,
        "peak_audit": {"unexplained_strong_peaks": unexplained},
        "candidates": results,
    }, ensure_ascii=False)


MSMS_CALC_TOOLS = [
    calc_exact_mass,
    calc_ppm,
    enumerate_formulas,
    calc_isotope_pattern,
    find_complementary_ions,
    match_neutral_loss,
    evaluate_structure_hypotheses,
]


def annotate_peaks(formula: str, peaks: str = "") -> str:
    """一次性给整张 MS2 谱的所有峰标注碎片离子子式候选(替代逐个 calc_exact_mass)。

    用法: annotate_peaks(formula="C15H10O7", peaks="285.04 12;257.045 18;179.034 62;151.039 100;...")
    或 peaks="285.04:12,257.045:18,..."。
    返回 JSON: {"formula":.., "peaks":[{"mz":..,"intensity":..,"candidates":[{"formula":"C8H5O3","mass":..,"ppm":..}]}...]}
    - 算法:按分子式各元素计数上限枚举所有子式,质量与观测峰 m/z([M+H]+ 假设)做 ppm 容差匹配,
      每峰返回至多 3 个质量偏差最小的候选子式;
    - 推荐:整谱一次调用,不要对每个峰反复调用 calc_exact_mass。
    """
    import json as _json

    from ..spectrum.parser import SpectrumDoc, Peak
    from ..spectrum.fragmentation import annotate_fragments

    try:
        pairs = []
        for seg in str(peaks or "").replace(" ", "").split(";"):
            if not seg:
                continue
            if ":" in seg:
                mz_s, int_s = seg.split(":", 1)
            else:
                parts = [x for x in seg.split(",") if x]
                if len(parts) != 2:
                    continue
                mz_s, int_s = parts
            pairs.append((float(mz_s), float(int_s)))
    except Exception as exc:
        return _json.dumps({"error": f"峰表解析失败: {exc}; 格式: mz:强度;mz:强度", "usage": True})

    if not pairs:
        return '{"error": "peaks 为空; 格式: 285.04:12;257.045:18;..."}'

    doc = SpectrumDoc(source="peaks")
    doc.ms2 = [Peak(m, i) for m, i in pairs]
    try:
        anns = annotate_fragments(doc, formula, tolerance_ppm=10.0)
    except Exception as exc:  # noqa: BLE001
        return _json.dumps({"error": f"子式枚举失败: {exc}"})

    from ..spectrum.checks import _parse_formula_counts

    if _parse_formula_counts(formula) is None:
        return _json.dumps({"error": f"分子式 '{formula}' 无法解析"})

    return _json.dumps({
        "formula": formula,
        "n_peaks": len(anns),
        "n_explainable": sum(1 for a in anns if a.explainable),
        "peaks": [a.to_dict() for a in anns],
    }, ensure_ascii=False)

MSMS_CALC_TOOLS.append(annotate_peaks)
