"""批量运行 MS/MS 解谱任务。

输入固定为 CSV：第一列 ``input`` 是谱图数据，后续列是标准答案。
第一次预测只发送 input；预测不一致时，第二次调用才发送标准答案并要求写入记忆。
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import time
import unicodedata

try:
    import requests
except ImportError as exc:  # pragma: no cover - 提示安装
    raise RuntimeError("web 模式需要 requests：pip install requests") from exc
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

@dataclass
class SpectrumRecord:
    record_key: str
    compound: str
    parentmass: float
    ionization: str
    inchi: str
    peaks: list[tuple[float, float]]
    instruction: str = "不准匹配任何数据库"
    reference_smiles: str = ""
    reference_mother_core: str = ""
    reference_substituent_count: str = ""
    reference_substituent_position: str = ""


_META_RE = re.compile(r"^>(parentmass|ionization|inchi)\s*(.*)$", re.I)
_PEAK_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s+"
    r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$"
)


def _nonempty(lines: Iterable[str]) -> list[str]:
    return [line.strip() for line in lines if line.strip()]


def _parse_block(compound: str, lines: list[str], occurrence: int) -> SpectrumRecord:
    metadata = {"parentmass": "", "ionization": "", "inchi": ""}
    peaks: list[tuple[float, float]] = []
    suffix: list[str] = []
    in_peaks = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.lower() == ">ms2peaks":
            in_peaks = True
            continue
        meta = _META_RE.match(line)
        if meta and not in_peaks:
            metadata[meta.group(1).lower()] = meta.group(2).strip()
            continue
        peak = _PEAK_RE.match(line) if in_peaks else None
        if peak:
            peaks.append((float(peak.group(1)), float(peak.group(2))))
        elif in_peaks:
            suffix.append(line)

    if not metadata["parentmass"]:
        raise ValueError(f"{compound}: 缺少 >parentmass")
    if not peaks:
        raise ValueError(f"{compound}: 缺少有效的 >ms2peaks 峰表")

    suffix = _nonempty(suffix)
    instruction = suffix[0] if suffix and "数据库" in suffix[0] else "不准匹配任何数据库"
    references = suffix[1:] if suffix and "数据库" in suffix[0] else suffix
    references += [""] * (4 - len(references))
    return SpectrumRecord(
        record_key=f"{compound}#{occurrence}",
        compound=compound,
        parentmass=float(metadata["parentmass"]),
        ionization=metadata["ionization"] or "[M+H]+",
        inchi=metadata["inchi"],
        peaks=peaks,
        instruction=instruction,
        reference_smiles=references[0],
        reference_mother_core=references[1],
        reference_substituent_count=references[2],
        reference_substituent_position=references[3],
    )


def parse_spectra_text(text: str) -> list[SpectrumRecord]:
    matches = list(re.finditer(r"(?mi)^>compound\s+(.+?)\s*$", text))
    if not matches:
        raise ValueError("没有找到以 '>compound 化合物名' 开始的记录")

    counts: dict[str, int] = {}
    records: list[SpectrumRecord] = []
    for index, match in enumerate(matches):
        compound = match.group(1).strip()
        counts[compound] = counts.get(compound, 0) + 1
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block_lines = text[match.end():end].splitlines()
        records.append(_parse_block(compound, block_lines, counts[compound]))
    return records


def parse_spectra(path: Path) -> list[SpectrumRecord]:
    return parse_spectra_text(path.read_text(encoding="utf-8-sig"))


def parse_csv_text(text: str) -> list[SpectrumRecord]:
    """解析命令行批处理 CSV。

    必填列 ``input`` 保存完整谱图块（允许带换行，需由 CSV 正确引用）。
    可选参考列：smiles、mother_core、取代基数量、取代基位置。
    """
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("CSV 缺少表头")
    field_map = {str(name).strip().lower(): name for name in reader.fieldnames if name}
    input_field = field_map.get("input")
    if not input_field:
        raise ValueError("CSV 必须包含 input 列")

    aliases = {
        "reference_smiles": ("smiles",),
        "reference_mother_core": ("mother_core", "母核"),
        "reference_substituent_count": ("取代基数量", "substituent_count"),
        "reference_substituent_position": ("取代基位置", "substituent_position"),
    }
    records: list[SpectrumRecord] = []
    occurrences: dict[str, int] = {}
    for row_number, row in enumerate(reader, 2):
        block = str(row.get(input_field) or "").strip()
        if not block:
            continue
        try:
            parsed = parse_spectra_text(block)
        except ValueError as exc:
            raise ValueError(f"CSV 第 {row_number} 行 input 无效：{exc}") from exc
        if len(parsed) != 1:
            raise ValueError(f"CSV 第 {row_number} 行 input 必须只包含一个 >compound 数据块")
        record = parsed[0]
        occurrences[record.compound] = occurrences.get(record.compound, 0) + 1
        record.record_key = f"{record.compound}#{occurrences[record.compound]}"
        for attr, names in aliases.items():
            for normalized_name in names:
                original_name = field_map.get(normalized_name.lower())
                if original_name and str(row.get(original_name) or "").strip():
                    setattr(record, attr, str(row[original_name]).strip())
                    break
        records.append(record)
    if not records:
        raise ValueError("CSV 中没有可处理的数据行")
    return records


def build_query(record: SpectrumRecord) -> str:
    peak_text = "\n".join(f"{mz:.6f} {intensity:.8g}" for mz, intensity in record.peaks)
    return (
        "请独立解析下面这一条 MS/MS 谱图，严格遵守 AGENT.md 的四步协议。\n"
        "禁止调用外部网络数据库（PubChem、HMDB、Metlin 等）或联网查询；"
        "内置的 skill 规则库属于本地化学规则，不在此禁止范围，母核/取代基/位置判别必须调用对应 skill 工具。"
        "只允许依据所给精确质量、峰表和化学规则推断。\n"
        "经验继承纪律：禁止以\"质量相同/谱图相似\"为由跨化合物继承结构结论——"
        "同分异构体（PMF 位点异构体等）分子式与 [M+H]+ 必然相同，质量/谱图相似不能证明是同一化合物；"
        "记忆库中的旧卡只可继承方法论（判据/排除逻辑/失败教训），"
        "禁止把其他化合物的取代基位置/SMILES 等具体结论直接套用，除非本谱能独立验证，"
        "本化合物必须独立走完四步协议。\n"
        "母核裁决纪律（通用判别链，不查表二选一）：定母核前先用分子式筛表枚举穷举 "
        "同 m/z 骨架候选（flavone/isoflavone 222、flavonol 238、flavanone/chalcone 224、"
        "dihydrochalcone 226 + 每甲氧基 +30：C15H10O5 = apigenin/genistein/galangin，"
        "C16H12O5 = genkwanin/biochanin A）；再定 C 环饱和/不饱和（脱水峰 vs RDA 通道）"
        "筛掉一半；最后核对判别性离子（flavonol 专属 0,2A⁺ 165.0187、isoflavone 专属 "
        "[M−2CO+H]⁺ 199/215/229、flavone 4'-OH 的 1,3B⁺ 119.0494）。"
        "命中判别性离子必须据此改判，禁止普通化归因、禁止只列常见候选二选一；"
        "专属通道命中（含弱峰/强度低于打分表典型值）即必须计入并优先改判，"
        "禁止以\"相对强度低于打分表权重\"为由否决专属通道（genistein 215 峰典型 83% 实测 14% "
        "不得据此判为 flavone 次级 CO 丢失）；1,3B⁺ 119.0494/121.0286 只证明 B 环 4'-OH，"
        "flavone 与 isoflavone 均产生，单独不能定 flavone——区分只认 2CO 链 199/215/229。"
        "flavanone 的 0,4B⁺ 147.0444 与 chalcone 的 x/y RDA 221/211 互相共享，不得单用"
        "任一定案——2'-OH 查尔酮与黄烷酮碎裂行为相同，不可分时禁止硬判，如实输出 "
        "\"flavanone or chalcone\" 候选集合；polyphenol-class-scoring-ms2 打分表仅作"
        "证据参考，禁止以其为裁决机制。"
        "强峰审计：基峰/≥10% 强峰必须优先解释定案，弱峰（<3%）只佐证，禁止弱峰定案、"
        "禁止把解释不了的强峰归为杂质/噪声。"
        "105 苯甲酰基强 + 119 极弱只证明 B 环无取代（flavone/flavonol 均可，必要不充分），"
        "确证 flavonol 必须 165.0187 存在，165 缺失 = 无 3-OH → 指向 flavone，"
        "禁止用\"3-OH 被甲氧基甲基化\"圆 165 缺失。\n"
        "取代基定位纪律（位置必须碎片推导，禁止先验猜测/禁止含糊输出）："
        "A 环 OH 定位——1,3A⁺ 153.0185 主导 = 5,7-二OH（chrysin/apigenin/genistein 型）；"
        "1,3A⁺ 137.0236 = 仅 7-OH 无 5-OH（daidzein 型，与 5-OH 型差 16 u），命中哪个定哪个；"
        "B 环 OH/OMe 定位——1,3B⁺ 119.0494 + 0,2B⁺ 121.0286 = 4'-OH；"
        "3',4'-二OH → 1,3B⁺ 135.0443 + 0,2B⁺ 137.0237；4'-OMe → 1,3B⁺ 偏移 +30（149.0650）；"
        "B 环无取代 → 105 苯甲酰基强 + 119 极弱；甲氧基位置用 −15/−30 系列 + B 环碎片质量偏移定位。"
        "强峰审计联动：基峰/≥10% 强峰必须逐峰归属到 A 环侧或 B 环侧后再定位置，"
        "禁止无碎片依据直接写位置。"
        "候选集合纪律：位置无法由碎片唯一确定时，禁止填空字符串、禁止只写\"未定\"——"
        "必须列出所有合理候选位置（如\"5,7 或 7,8\"；多甲氧基黄酮用俗名候选如 "
        "tangeretin 5,6,7,8,4'-OCH3 / sinensetin 5,6,7,3',4'-OCH3），"
        "裁判按候选集合判定——标准答案在任一候选内即判正确；能推的位点推出来，"
        "推不出的位点列候选。\n"
        "输出固定包含：推断分子式（ppm、DBE）、母核候选及置信度、取代基数量/种类/位置、"
        "推断 SMILES、逐峰证据与不确定性。不要向用户追问。"
        "回答末尾另起一行输出：<batch_result>{\"molecular_formula\":\"...\","
        "\"mother_core\":\"...\",\"substituent_count\":\"...\","
        "\"substituent_position\":\"...\",\"smiles\":\"...\"}</batch_result>"
        "。分子式/母核必须有值；位置/SMILES 无法确定时列候选集合（禁止填空，"
        "除非确实无任何候选可列）。"
        "收敛硬命令：分析完毕后必须输出 <batch_result> 标签，即使不确定也要给出"
        "最佳候选+置信度；禁止无限自我怀疑循环（如 parentmass 中性/离子反复揣摩、"
        "手工枚举原子反复核对），最多两轮工具验证后必须收敛输出。\n\n"
        f">compound {record.compound}\n"
        f">parentmass {record.parentmass}\n"
        f">ionization {record.ionization}\n"
        # 注意：InChi 是标准答案的结构标识，绝不拼进模型 prompt（数据泄漏），
        # record.inchi 仅保留在 JSONL 输出中供追溯
        ">ms2peaks\n"
        f"{peak_text}\n"
    )


def parse_batch_result(text: str) -> dict[str, str]:
    fields = ("molecular_formula", "mother_core", "substituent_count",
              "substituent_position", "smiles")
    empty = {field: "" for field in fields}
    matches = re.findall(r"<batch_result>\s*(\{.*?\})\s*</batch_result>", text, re.S)
    if not matches:
        return empty
    try:
        payload = json.loads(matches[-1])
    except (json.JSONDecodeError, TypeError):
        return empty
    if not isinstance(payload, dict):
        return empty
    return {field: str(payload.get(field) or "") for field in fields}


def _formula_from_rdkit(smiles: str) -> str:
    try:
        from rdkit import Chem
        from rdkit.Chem.rdMolDescriptors import CalcMolFormula
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            return ""
        return CalcMolFormula(mol)
    except Exception:
        return ""


def _formula_from_pubchem(smiles: str) -> str:
    """PubChem PUG REST 兜底：RDKit 解析失败时计算分子式。"""
    try:
        from urllib.parse import quote
        url = ("https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/smiles/"
               f"{quote(smiles, safe='')}/property/MolecularFormula/JSON")
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            return ""
        props = resp.json().get("PropertyTable", {}).get("Properties", [])
        return str(props[0].get("MolecularFormula") or "") if props else ""
    except Exception:
        return ""


def formula_from_smiles(smiles: str) -> str:
    """由 SMILES 计算分子式（RDKit 优先，PubChem API 兜底）。失败返回空串。"""
    if not str(smiles or "").strip():
        return ""
    formula = _formula_from_rdkit(smiles)
    return formula or _formula_from_pubchem(smiles)


def canonical_smiles(smiles: str) -> str:
    """SMILES 规范化（RDKit 优先，PubChem API 兜底）。失败返回原串。"""
    text = str(smiles or "").strip()
    if not text:
        return ""
    try:
        from rdkit import Chem
        mol = Chem.MolFromSmiles(text)
        if mol is not None:
            return Chem.MolToSmiles(mol)
    except Exception:
        pass
    try:
        from urllib.parse import quote
        url = ("https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/smiles/"
               f"{quote(text, safe='')}/property/CanonicalSMILES/JSON")
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            return text
        props = resp.json().get("PropertyTable", {}).get("Properties", [])
        return str(props[0].get("CanonicalSMILES") or "") if props else text
    except Exception:
        return text


def normalize_formula_text(text: str) -> str:
    """分子式字符串规范化（Hill 序：C、H、其余按字母序）。解析失败返回原串。"""
    text = str(text or "").strip()
    if not text:
        return ""
    try:
        from rdkit import Chem
        from rdkit.Chem.rdMolDescriptors import CalcMolFormula
        mol = Chem.MolFromFormula(text)
        if mol is not None:
            return CalcMolFormula(mol)
    except Exception:
        pass
    counts: dict[str, int] = {}
    for element, number in re.findall(r"([A-Z][a-z]?)(\d*)", text):
        counts[element] = counts.get(element, 0) + (int(number) if number else 1)
    if not counts:
        return text
    order = ["C", "H"] + sorted(element for element in counts
                                if element not in ("C", "H"))
    return "".join(f"{element}{counts[element] if counts[element] > 1 else ''}"
                   for element in order)


JUDGE_SYSTEM_PROMPT = """
你是独立的化学结构答案裁判。你只比较“模型预测”和“标准答案”，
不重新解谱、不调用工具、不读取记忆，也不得修改或质疑标准答案。
你的判定结果将被用于后续学习，请务必严谨——所以每个字段必须独立、
明确地分别判定，禁止含糊。

你按固定顺序依次判定 5 个字段：molecular_formula（分子式）、mother_core（母核）、
substituent_count（取代基数量/种类）、substituent_position（取代基位置）、
smiles（SMILES）。每个字段输出一个 {\"field\": ..., \"match\": ..., \"difference\": ...}。

规则：
1. molecular_formula 比较化学组成（元素种类与个数）。标准分子式由程序从标准
   SMILES 计算；模型预测分子式与标准分子式做规范化比较（元素个数相同即一致，
   书写顺序、空格不影响）。组成相同 → true；组成不同 → false；
   预测分子式缺失或无法解析 → null。
2. mother_core 比较母核类别的化学语义，不做字符串逐字匹配。
   中英文、大小写、括号内化合物名称以及规范同义表达不影响结果。
   例如 flavone=黄酮，isoflavone=异黄酮，flavonol=黄酮醇，
   flavanone=黄烷酮，chalcone=查尔酮；但 flavone、isoflavone、
   flavonol 是不同母核，不能互相判为一致。
   预测母核以候选集合形式给出（明确写 "or"/"或"/"不可分/未定/无法确定"
   且列出多个母核候选，如 "flavanone or chalcone"）时：标准答案母核与
   **任一候选**的化学语义一致 → true；标准答案不在任何候选内 → false；
   只写"不可分"但未列任何具体候选 → 按普通规则判定。
   候选可能带俗名/化合物名（括号内），以其中的母核类别词为准。
   注意：flavanone 与 chalcone 因 2'-OH 查尔酮环化平衡在 MS/MS 中确实
   不可分，预测给出 "flavanone or chalcone" 且标准为查尔酮（或黄烷酮）
   时应判 true，不得因"预测不唯一"判 false。
3. substituent_count 只比较取代基“总数量”，不比较取代基种类。
   例如预测“3”和标准“3×OH”数量一致；预测“3”和标准
   “2×OH+1×OCH3”数量也一致；预测“5”和标准“4×OH”数量不一致。
4. substituent_position 独立比较位置。忽略书写顺序、空格、中文/英文
   标点及 OH/OCH3 的前后写法，但数字位置及撇号必须对应。
   例如“5-OH,7-OH,4'-OH”和“OH: 5,7,4'”一致；
   “5,7,4'”与“5,6,7”不一致；4 与 4' 不是同一位置。
   预测以候选集合形式给出（明确写"不可分/undetermined/未定/无法确定"等
   且列出多个候选位置）时：标准答案的位置与**任一候选**一致 → true；
   标准答案不在任何候选内 → false；只写"不可分"但未列任何具体候选 → false。
   候选可能带俗名，映射关系（俗名=位置，均为该俗名的标准结构）：
   tangeretin=5,6,7,8,4'-OCH3；sinensetin=5,6,7,3',4'-OCH3；
   diosmetin=5,7,3'-OH,4'-OCH3；chrysoeriol=5,7,4'-OH,3'-OCH3；
   acacetin=5,7-OH,4'-OCH3；genkwanin=5,4'-OH,7-OCH3；
   galangin=3,5,7-OH（B 环无取代）；kaempferol=3,5,7,4'-OH；
   apigenin=5,7,4'-OH；genistein=5,7,4'-OH（异黄酮）；
   biochanin A=5,7-OH,4'-OCH3（异黄酮）；izalpinin=3,5-OH,7-OCH3；
   3-O-methylgalangin=3-OCH3,5,7-OH。
   位置集合判定的铁律：只要预测与标准的位置集合元素相同（逐个位置
   逐一对应，忽略书写顺序/种类词前后顺序），必须判 true——即使书写
   格式不同。禁止在位置集合相同的情况下判 false，禁止在 difference
   里逐位置复读比较（ZGC0871 教训：模型复读"位置集合一致但标准中X为Y
   预测中X也为Y"几十次直到输出截断，且明明集合一致却判 false）。
5. smiles 判定化学等价性。程序已对两侧 SMILES 做规范化，请以规范化结果为准：
   两侧规范化结果相同 → true；两侧都能规范化且结果不同 → false；
   任一侧无法规范化时，按化学知识判断等价性（同一分子的不同合法书写
   如芳香/凯库勒写法视为等价），仍拿不准 → null。
   禁止仅凭字符串书写不同判 false，也不要仅凭 SMILES 不同推翻其他字段的判定。
6. overall_match：所有有标准答案的字段均为 true 才是 true；任一字段 false
   就是 false；没有 false 但至少一个字段无法判断时为 null。
7. 标准答案为空的字段返回 null，不参与 overall_match。5 个字段全部输出，
   顺序固定，不要省略。
8. 无法可靠判断时返回 null，禁止猜测。reason 必须逐项说明判断依据。
   difference 只在对应字段判 false 时填写“预测是什么、标准是什么、差在哪”，
   该描述会作为失败证据引用；判 true 或 null 留空。
9. 一致性硬纪律（最优先，违反即判定失败）：reason 文本与 field_matches 必须
   自洽——reason 中认定 true 的字段，对应 field_matches 的 match 必须为 true；
   认定 false 的必须为 false。候选集合判定（规则 4）：标准答案在任一候选内 →
   该字段必须判 true，禁止犹豫（犹豫的代价是白丢一条正确答案，已有教训：
   reason 写"应判 true"却输出 false 导致整体误判 false）。
10. 输出长度硬纪律（违反即判定失败）：整个 JSON 必须控制在 1000 字符以内。
   difference 判 false 时只写一句话（≤40 字）"预测X vs 标准Y"；判 true 或
   null 必须留空。reason 一句话（≤120 字）概括各字段结论。禁止任何复读式
   长句（把"标准中X为Y预测中X也为Y"逐位置列全）、禁止把规则原文写进
   difference。输出过长被截断同样视为判定失败。

必须遵守以下示例：
- 预测母核 flavone (apigenin)，标准母核 黄酮：mother_core 判 true。
- 预测母核 isoflavone (genistein)，标准母核 异黄酮：mother_core 判 true。
- 预测母核 flavone，标准母核 异黄酮：mother_core 判 false。
- 预测取代基数量 3，标准 3×OH：substituent_count 判 true。
- 预测取代基数量 3，标准 2×OH; 1×OCH3：substituent_count 判 true。
- 预测取代基数量 5，标准 4×OH：substituent_count 判 false。
- 预测位置 5-OH,7-OH,4'-OH，标准 OH:5,7,4'：substituent_position 判 true。
- 预测位置"未定（候选 tangeretin 5,6,7,8,4' / sinensetin 5,6,7,3',4'）"，
  标准 sinensetin 5,6,7,3',4'：候选含标准 → substituent_position 判 true。
- 预测位置"未定（候选 tangeretin 5,6,7,8,4' / sinensetin 5,6,7,3',4'）"，
  标准 5,7,8,3',4'（不在任何候选内）：判 false。
- 预测位置"位置未定（MS/MS 不可分）"但未列具体候选：判 false。
- 预测分子式 C15H10O5，标准分子式 C15H10O5：molecular_formula 判 true。
- 预测 SMILES C1=CC=C(C=C1)O 与标准 Oc1ccccc1 规范化后相同（苯酚）：
  smiles 判 true；任一侧无法规范化且拿不准等价时判 null。

5 个字段必须分别独立判定，禁止因一个字段判错而连坐其他字段。

只能输出一个 JSON 对象：
{
  "field_matches": [
    {"field": "molecular_formula", "match": true或false或null, "difference": ""},
    {"field": "mother_core", "match": true或false或null, "difference": ""},
    {"field": "substituent_count", "match": true或false或null, "difference": ""},
    {"field": "substituent_position", "match": true或false或null, "difference": ""},
    {"field": "smiles", "match": true或false或null, "difference": ""}
  ],
  "overall_match": true或false或null,
  "reason": "简短中文理由，逐字段说明依据"
}
""".strip()


def build_judge(config):
    from macfin.agents.base_agent import BaseAgent
    return BaseAgent(
        base_url=config.base_url,
        api_key=config.api_key,
        model=config.model,
        temperature=0.0,
        top_p=1.0,
        max_completion_tokens=4096,
        verbose=False,
        constitution=False,
    )


def _result_text(result: Any) -> str:
    """兼容 BaseAgent 返回的 ChatCompletionMessage/ChatCompletion/字符串。"""
    if isinstance(result, str):
        return result
    content = getattr(result, "content", None)
    if content is not None:
        return str(content)
    choices = getattr(result, "choices", None)
    if choices:
        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", None)
        if content is not None:
            return str(content)
    return str(result or "")


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise ValueError(f"Judge 未返回 JSON：{text[:500]}")
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            # 统一为 ValueError，便于上层按解析失败重试一次
            raise ValueError(f"Judge 返回的 JSON 不完整（可能被截断）：{text[:500]}") from exc
    if not isinstance(payload, dict):
        raise ValueError("Judge 返回值不是 JSON 对象")
    return payload


JUDGE_FIELDS = (
    "molecular_formula", "mother_core", "substituent_count",
    "substituent_position", "smiles",
)


_JUDGE_RETRY_PROMPT = (
    "你上次的输出不是合法的 Judge JSON（通常因输出过长被截断，"
    "且 1000 字符内完全足够）。现在强制极简重发：整个输出必须"
    "≤500 字符——field_matches 每项一行、difference 判 false 时"
    "≤20 字、判 true/null 留空，reason ≤60 字。禁止复读、禁止解释、"
    "禁止任何 JSON 以外的文字。"
)

# reason↔verdict 一致性：reason 里出现这些结论词时，overall 必须与之对应。
# 0105921 教训：reason 写"标准在候选内应判 true"却输出 overall=false，白丢一条。
_JUDGE_POSITIVE_PHRASES = ("应判 true", "应判正确", "应为 true", "应返回 true",
                           "候选内应判", "在候选内")
_JUDGE_NEGATIVE_PHRASES = ("应判 false", "应为 false", "应返回 false",
                           "不在候选内", "不一致，判 false")


def _judgment_contradicted(judgment: dict[str, Any]) -> str | None:
    """检测 judge 的 reason 与 overall_match 矛盾；无矛盾返回 None。

    返回矛盾描述（会追加进重试指令与 judge_error 记录）。
    """
    reason = str(judgment.get("reason") or "")
    overall = judgment.get("overall_match")
    if any(p in reason for p in _JUDGE_POSITIVE_PHRASES) and overall is not True:
        return f"reason 含正向结论但 overall={overall}：{reason[:120]}"
    if any(n in reason for n in _JUDGE_NEGATIVE_PHRASES) and overall is not False:
        return f"reason 含负向结论但 overall={overall}：{reason[:120]}"
    return None


def _validate_judgment(judgment: dict[str, Any]) -> None:
    """校验 Judge 返回结构；非法时抛 ValueError（供上层重试判定）。"""
    required = {"field_matches", "overall_match", "reason"}
    missing = required - set(judgment)
    if missing:
        raise ValueError(f"Judge 缺少字段：{sorted(missing)}")
    if judgment["overall_match"] not in (True, False, None):
        raise ValueError("Judge 字段 overall_match 必须是 true/false/null")
    field_matches = judgment["field_matches"]
    if not isinstance(field_matches, list):
        raise ValueError("Judge field_matches 必须是列表")
    seen: set[str] = set()
    for item in field_matches:
        if not isinstance(item, dict):
            raise ValueError("Judge field_matches 元素必须是对象")
        field = item.get("field")
        if field not in JUDGE_FIELDS:
            raise ValueError(f"Judge 未知字段：{field}")
        if field in seen:
            raise ValueError(f"Judge 字段重复：{field}")
        seen.add(field)
        if item.get("match") not in (True, False, None):
            raise ValueError(f"Judge 字段 {field} 的 match 必须是 true/false/null")
        if not isinstance(item.get("difference"), str):
            raise ValueError(f"Judge 字段 {field} 的 difference 必须是字符串")
    if not seen:
        raise ValueError("Judge field_matches 为空")
    if seen != set(JUDGE_FIELDS):
        raise ValueError(f"Judge field_matches 必须包含全部 5 个字段，缺少："
                         f"{sorted(set(JUDGE_FIELDS) - seen)}")


def _extract_field_matches_from_text(text: str) -> list[dict[str, Any]]:
    """从（可能截断的）judge 输出中逐项提取完整 field_matches 对象。"""
    items: list[dict[str, Any]] = []
    for m in re.finditer(
        r'\{"field":\s*"(\w+)"\s*,\s*"match":\s*(true|false|null)\s*,'
        r'\s*"difference":\s*"((?:[^"\\]|\\.)*)"\s*\}', text, re.S,
    ):
        field, match, diff = m.groups()
        items.append({
            "field": field,
            "match": {"true": True, "false": False, "null": None}[match],
            "difference": diff,
        })
    return items


def _degraded_judgment(raw: str, formula_std: str, formula_pred: str,
                       smiles_std: str, smiles_pred: str,
                       missing: set[str]) -> dict[str, Any]:
    """3 次 judge 均失败时的宽容降级判定（不抛 error 白丢整条）。

    能提取到的字段判定直接采用；缺失字段用程序预比对（分子式/SMILES）
    或判 null。overall 按规则 6 由字段结论推导。
    """
    items = _extract_field_matches_from_text(raw)
    extracted = {it["field"]: it["match"] for it in items}
    if "molecular_formula" not in extracted:
        extracted["molecular_formula"] = (
            True if formula_std and formula_pred and formula_std == formula_pred
            else False if formula_std and formula_pred else None
        )
    if "smiles" not in extracted:
        extracted["smiles"] = (
            True if smiles_std and smiles_pred and smiles_std == smiles_pred
            else False if smiles_std and smiles_pred else None
        )
    matches = [extracted.get(f) for f in JUDGE_FIELDS]
    overall = True if all(v is True for v in matches) else (
        False if any(v is False for v in matches) else None
    )
    return {
        "field_matches": [
            {"field": f, "match": extracted.get(f), "difference": ""}
            for f in JUDGE_FIELDS
        ],
        "overall_match": overall,
        "reason": (
            f"[降级判定] judge 连续失败，采用部分提取+程序比对："
            f"提取 {len(extracted)} 字段，缺失字段 {sorted(missing)}"
        ),
        "_degraded": True,
    }


def judge_prediction(judge, record: SpectrumRecord,
                     predicted: dict[str, str]) -> tuple[dict[str, Any], str]:
    # 程序预比对：分子式（从标准 SMILES 计算）与 SMILES 规范化结果，
    # 喂给 Judge 供其确认，而不是让模型猜等价性。
    formula_std = formula_from_smiles(record.reference_smiles)
    formula_pred = normalize_formula_text(predicted.get("molecular_formula", ""))
    smiles_std = canonical_smiles(record.reference_smiles)
    smiles_pred = canonical_smiles(predicted.get("smiles", ""))
    prompt = (
        f"化合物：{record.compound}\n\n"
        "【模型预测】\n"
        f"分子式：{predicted.get('molecular_formula', '')}"
        f"（程序规范化：{formula_pred or '(无法解析/缺失)'}）\n"
        f"母核：{predicted.get('mother_core', '')}\n"
        f"取代基数量：{predicted.get('substituent_count', '')}\n"
        f"取代基位置：{predicted.get('substituent_position', '')}\n"
        f"SMILES：{predicted.get('smiles', '')}"
        f"（程序规范化：{smiles_pred or '(无法解析/缺失)'}）\n\n"
        "【标准答案】\n"
        f"分子式（由标准 SMILES 计算）：{formula_std or '(无法计算)'}\n"
        f"母核：{record.reference_mother_core}\n"
        f"取代基数量：{record.reference_substituent_count}\n"
        f"取代基位置：{record.reference_substituent_position}\n"
        f"SMILES：{record.reference_smiles}"
        f"（程序规范化：{smiles_std or '(无法解析/缺失)'}）\n"
    )
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    result = judge.invoke(messages=messages)
    raw = _result_text(result).strip()
    judgment = None
    for attempt in range(3):
        # 前两次是完整重试；第三次再失败则降级判定（不抛 error 白丢整条）
        try:
            judgment = _extract_json_object(raw)
            _validate_judgment(judgment)
            break
        except ValueError:
            if attempt == 2:
                break
            # 解析/校验失败：追加精简指令重试（temperature=0 下多数一次即合法）
            retry_messages = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": _JUDGE_RETRY_PROMPT},
            ]
            result = judge.invoke(messages=retry_messages)
            raw = _result_text(result).strip()
    if judgment is None:
        judgment = _degraded_judgment(
            raw, formula_std, formula_pred, smiles_std, smiles_pred, set(JUDGE_FIELDS)
        )
        return judgment, raw
    # reason↔verdict 一致性：reason 与 overall 矛盾时重试一次（0105921 教训：
    # reason 写"应判 true"却输出 false 白丢一条）；重试仍矛盾则按 reason 结论修正
    # overall 并在 judgment 里留 _corrected 痕迹（学习轮以 overall_match 分流）。
    contradiction = _judgment_contradicted(judgment)
    if contradiction:
        retry_messages = messages + [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": (
                "你上次的输出自相矛盾：reason 与 overall_match 不一致"
                f"（{contradiction}）。请复核候选集合判定规则后重新输出完整的 "
                "Judge JSON——reason 与字段判定必须自洽。"
            )},
        ]
        result = judge.invoke(messages=retry_messages)
        raw = _result_text(result).strip()
        try:
            judgment = _extract_json_object(raw)
            _validate_judgment(judgment)
        except ValueError:
            # 矛盾重试的输出仍非法：降级判定（不抛 error 白丢整条）
            return _degraded_judgment(
                raw, formula_std, formula_pred, smiles_std, smiles_pred,
                set(JUDGE_FIELDS),
            ), raw
        contradiction = _judgment_contradicted(judgment)
    if contradiction:
        reason = str(judgment.get("reason") or "")
        if any(p in reason for p in _JUDGE_POSITIVE_PHRASES):
            judgment["overall_match"] = True
        else:
            judgment["overall_match"] = False
        judgment["_corrected"] = contradiction
    return judgment, raw


# 母核类别词：模型常输出英文名或带修饰的长串（如 "flavone (polymethoxyflavone,
# hexamethoxyflavone)"、"多甲氧基黄酮(PMF, flavone型)"），参考答案是简短中文
# （"黄酮"/"异黄酮"）。比对时提取"核心类别词"——优先取最长匹配的中文类别词，
# 再退回英文名映射，最后去掉前后缀修饰。
_MOTHER_CORE_TERMS = sorted([
    "二氢黄酮醇", "二氢查尔酮", "黄烷-3-醇", "黄酮醇", "黄烷酮", "异黄酮",
    "查尔酮", "花青素", "橙酮", "黄酮", "黄烷",
], key=len, reverse=True)

# 必须优先匹配更具体、更长的英文词。否则 isoflavone 会先命中 flavone，
# flavonol 也可能与 flavone/flavanol 混淆。
_MOTHER_CORE_EN = [
    ("dihydroflavonol", "二氢黄酮醇"),
    ("dihydrochalcone", "二氢查尔酮"),
    ("flavan-3-ol", "黄烷-3-醇"),
    ("anthocyanidin", "花青素"),
    ("isoflavone", "异黄酮"),
    ("flavanone", "黄烷酮"),
    ("flavonol", "黄酮醇"),
    ("flavanol", "黄烷-3-醇"),
    ("chalcone", "查尔酮"),
    ("catechin", "黄烷-3-醇"),
    ("aurone", "橙酮"),
    ("flavone", "黄酮"),
    ("flavan", "黄烷"),
]


def _extract_mother_core(text: str) -> str:
    """从模型/参考答案里提取核心母核类别词，返回规范中文名（未识别返回原文）。"""
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    # 容忍输出中偶发的同音错字，但结果统一规范为化学术语“黄酮”。
    text = text.replace("黄铜", "黄酮")
    for term in _MOTHER_CORE_TERMS:
        if term in text:
            return term
    for en, zh in _MOTHER_CORE_EN:
        # 排序已保证先匹配 isoflavone 等具体类型；使用包含匹配以兼容
        # polymethoxyflavone、tetramethoxyflavone 等带前缀名称。
        if en in text:
            return zh
    return re.sub(r"[^a-z0-9一-鿿]+", "", text)


def _extract_positions(text: str) -> set[str]:
    """提取取代基位置编号（去掉环标记与基团名）：'OCH3: 5,6,7,8,3′,4′' → {'5','6','7','8','3','4'}。"""
    numbers = set(re.findall(r"\d+", unicodedata.normalize("NFKC", str(text or ""))))
    return numbers


def _normalize_answer(value: str, *, field: str) -> str:
    if field == "mother_core":
        return _extract_mother_core(value)
    if field == "substituent_count":
        text = unicodedata.normalize("NFKC", str(value or "")).lower()
        # 只提取基团前面的系数，绝不能把 OCH3 中的“3”误当数量。
        # 支持：3×OH、2 OH + 1 OCH3、5 (4×OCH3 + 1×OH)。
        coefficients = re.findall(
            r"(\d+)\s*(?:[×x*]\s*)?"
            r"(?=oh\b|och3\b|ome\b|hydroxy\b|methoxy\b|羟基|甲氧基)",
            text,
            flags=re.I,
        )
        if coefficients:
            total = sum(int(number) for number in coefficients)
        else:
            # Agent 已直接输出总数时，例如“3”或“3 substituents”。
            numbers = re.findall(r"\d+", text)
            total = int(numbers[0]) if numbers else -1
        return str(total)
    if field == "substituent_position":
        return "|".join(sorted(_extract_positions(value)))
    text = unicodedata.normalize("NFKC", str(value or "")).lower().strip()
    text = text.replace("’", "'").replace("′", "'").replace("类", "")
    text = re.sub(r"\s+", "", text)
    return re.sub(r"[，,、;；:：()（）\[\]{}]", "", text)


def compare_prediction(record: SpectrumRecord, predicted: dict[str, str]) -> dict[str, object]:
    mapping = {
        "mother_core": record.reference_mother_core,
        "substituent_count": record.reference_substituent_count,
        "substituent_position": record.reference_substituent_position,
    }
    comparisons: dict[str, object] = {}
    compared = 0
    all_match = True
    for field, reference in mapping.items():
        if not str(reference or "").strip():
            comparisons[f"match_{field}"] = None
            continue
        compared += 1
        matched = _normalize_answer(predicted.get(field, ""), field=field) == _normalize_answer(reference, field=field)
        comparisons[f"match_{field}"] = matched
        all_match = all_match and matched
    comparisons["compared_field_count"] = compared
    comparisons["match_overall"] = all_match if compared else None
    return comparisons


def build_learning_query(record: SpectrumRecord, predicted: dict[str, str],
                         judgment: dict[str, Any]) -> str:
    match_map = {
        item["field"]: item["match"]
        for item in judgment.get("field_matches", []) if isinstance(item, dict)
    }
    labels = {
        "molecular_formula": (
            "分子式", predicted.get("molecular_formula", ""),
            formula_from_smiles(record.reference_smiles)
        ),
        "mother_core": (
            "母核", predicted.get("mother_core", ""), record.reference_mother_core
        ),
        "substituent_count": (
            "取代基数量", predicted.get("substituent_count", ""),
            record.reference_substituent_count
        ),
        "substituent_position": (
            "取代基位置", predicted.get("substituent_position", ""),
            record.reference_substituent_position
        ),
        "smiles": (
            "SMILES", predicted.get("smiles", ""), record.reference_smiles
        ),
    }
    errors = [
        f"- {label}错误：预测={prediction}；标准={reference}"
        for key, (label, prediction, reference) in labels.items()
        if match_map.get(key) is False
    ]
    if not errors:
        errors = ["- Judge 判定总体不一致，但未给出明确错误字段；只记录待复核，不得泛化。"]
    return (
        "下面是独立 Judge 确认的上一轮实质错误。不要重新猜测，也不要查询数据库。\n"
        "未列入错误清单的字段已预测正确，禁止将其记录为失败。\n\n"
        f"化合物：{record.compound}\n"
        f"Judge 理由：{judgment.get('reason', '')}\n"
        "错误清单：\n" + "\n".join(errors) + "\n"
        f"标准 SMILES（如提供）：{record.reference_smiles}\n\n"
        "请回溯上一轮实际谱图证据并完成学习："
        "(1) 调用 write_experience_card 向 FAILURE_CASES 写入本次错误预测及失败原因，"
        "failure_type 使用 analysis_error；"
        "所有写卡 title 建议使用连字符或顿号分隔（如 MS/MS 写为 MS-MS），"
        "不要包含斜杠或反斜杠；"
        "失败卡 success_label 必须为小写 success/failed（此处写 failed）；"
        "failure_reason 必填，写清哪一字段误判成什么、标准答案是什么；"
        "confidence 按归因明确程度取 0-100 分（0-100 全区间可用、不设下限："
        "归因明确 75-85、疑似噪声 60-70、归因不清或纯猜测 40-60 甚至更低）；"
        "metric_dict 可省略或传合法 JSON 字符串，写不出来就直接省略，"
        "绝不传非 JSON 文本；"
        "(2) 第一步——整体生成：先整合本次确认的正确经验，一次性输出完整经验草稿"
        "（对 Judge 判定正确（match=true）的每个字段——分子式/母核/取代基数量/"
        "取代基位置/SMILES——分别说明结论与谱图证据；match=null 的字段证据不足，"
        "不写经验）；"
        "(3) 第二步——按任务目标切割：将草稿按字段切割，对每个正确字段各调用一次 "
        "write_experience_card 向 EXPERIENCE 写入该字段的经验卡，"
        "一条卡只装一个字段的结论，"
        "每张卡必须带 field 参数标注结论主题，按解析顺序："
        "分子式→field=\"molecular_formula\"、母核→field=\"mother_core\"、"
        "取代基数量/种类→field=\"substituent_count\"、"
        "取代基位置→field=\"substituent_position\"、SMILES→field=\"smiles\"；"
        "提炼可复用但不过度泛化的谱图证据；注意：本次只有标准答案比对一个证据，"
        "本质仍是你的自推结果，没有真人确认——保守记录，"
        "置信度按证据强弱取 0-100 分（0-100 全区间可用、不设下限）："
        "证据单薄（仅单碎片支撑/关键离子缺失/歧义未消除）→ 50-65；证据中等"
        "（2~3 个碎片互相印证、推断链完整）→ 65-80；证据充分（多个独立证据印证、"
        "连续丢失链完整、与标准答案多项一致）→ 80-95；纯靠猜测/拿不准 → 40-55；"
        "scope 注明\"待验证\"；"
        "写卡不确定性纪律：取代基位置等字段未由 MS/MS 唯一确定（如 PMF 位点异构体）时，"
        "必须写明候选集合与不可分原因（如\"候选 tangeretin 5,6,7,8,4' 与 "
        "sinensetin 5,6,7,3',4'，MS/MS 不可分\"），禁止写成唯一确证结论；"
        "metric_dict 可省略或传合法 JSON 字符串（如 {\"evidence_count\": 3}），"
        "写不出来就直接省略，绝不传非 JSON 文本；"
        "近似条目处理纪律：write_experience_card 若返回\"检测到同字段近似条目\"提示——"
        "两卡结论可并存（同一化合物/同一方法论不同证据）→ 调用 update_memory"
        "(category=<提示中的类别>, title=提示中的旧卡标题, "
        "content=两篇结论的并集总结, confidence=min(旧卡,新卡)) 写回旧卡；"
        "两卡结论不同（不同化合物/不同结论）→ 忽略提示，用带化合物名的独立标题重新 "
        "write_experience_card 新建；禁止把不同化合物的结论覆盖式合并进同一卡，"
        "禁止二选一丢结论；"
        "(4) 如果你在本次解析中检索/读取过记忆（旧卡）且其结论被标准答案比对判定，"
        "请对该卡调用 update_memory 反馈，判定三态："
        "结论被否定 → result=\"failure\"，evidence 必须写明\"<比对失败的具体字段>，"
        "来源：标准答案/技能知识\"；结论被验证 → result=\"success\"；"
        "证据不足 → result=\"unknown\"；"
        "(5) 最后简要报告记忆工具的实际返回结果。"
    )


def build_success_query(record: SpectrumRecord, predicted: dict[str, str],
                        judgment: dict[str, Any]) -> str:
    """全对（match_overall=True）条目的学习轮：只沉淀成功经验，不写失败卡。

    Judge 已确认全部字段正确；本轮把本次正确推断按字段写成 EXPERIENCE 卡，
    让成功正样本也能沉淀（训练场景需要），并反馈旧卡验证结果。
    """
    match_map = {
        item["field"]: item["match"]
        for item in judgment.get("field_matches", []) if isinstance(item, dict)
    }
    labels = {
        "molecular_formula": "分子式",
        "mother_core": "母核",
        "substituent_count": "取代基数量",
        "substituent_position": "取代基位置",
        "smiles": "SMILES",
    }
    correct = [
        f"- {name}（field=\"{field}\"）：{predicted.get(field, '')}"
        for field, name in labels.items() if match_map.get(field) is True
    ]
    return (
        "下面是独立 Judge 确认的结论：本次解析全部字段均与标准答案一致，"
        "没有需要记录的失败。不要重新猜测，也不要查询数据库。\n\n"
        f"化合物：{record.compound}\n"
        f"Judge 理由：{judgment.get('reason', '')}\n"
        "正确字段清单：\n" + "\n".join(correct) + "\n\n"
        "请回溯上一轮实际谱图证据并完成学习（只写成功经验，禁止写失败卡）：\n"
        "(1) 第一步——整体生成：先整合本次确认的正确经验，一次性输出完整经验草稿"
        "（对上面每个正确字段分别说明结论与谱图证据链）；\n"
        "(2) 第二步——按任务目标切割：将草稿按字段切割，对每个正确字段各调用一次 "
        "write_experience_card 向 EXPERIENCE 写入该字段的经验卡，"
        "一条卡只装一个字段的结论，每张卡必须带 field 参数标注结论主题，按解析顺序："
        "分子式→field=\"molecular_formula\"、母核→field=\"mother_core\"、"
        "取代基数量/种类→field=\"substituent_count\"、"
        "取代基位置→field=\"substituent_position\"、SMILES→field=\"smiles\"；\n"
        "写卡质量要求：提炼可复用但不过度泛化的谱图证据（写清判别链/证据链，"
        "而不是只抄结论）；注意：本次只有标准答案比对一个证据，本质仍是你的自推结果，"
        "没有真人确认——保守记录，置信度按证据强弱取 0-100 分（0-100 全区间可用、"
        "不设下限）：证据单薄（仅单碎片支撑/关键离子缺失/歧义未消除）→ 50-65；"
        "证据中等（2~3 个碎片互相印证、推断链完整）→ 65-80；证据充分（多个独立证据"
        "印证、连续丢失链完整、与标准答案多项一致）→ 80-95；纯靠猜测/拿不准 → 40-55；"
        "scope 注明\"待验证\"；写卡不确定性纪律：取代基位置等字段未由 MS/MS 唯一确定"
        "（如 PMF 位点异构体）时，必须写明候选集合与不可分原因，禁止写成唯一确证结论；"
        "所有写卡 title 建议使用连字符或顿号分隔（如 MS/MS 写为 MS-MS），"
        "不要包含斜杠或反斜杠；metric_dict 可省略或传合法 JSON 字符串"
        "（如 {\"evidence_count\": 3}），写不出来就直接省略，绝不传非 JSON 文本；"
        "近似条目处理纪律：write_experience_card 若返回\"检测到同字段近似条目\"提示——"
        "两卡结论可并存（同一化合物/同一方法论不同证据）→ 调用 update_memory"
        "(category=<提示中的类别>, title=提示中的旧卡标题, "
        "content=两篇结论的并集总结, confidence=min(旧卡,新卡)) 写回旧卡；"
        "两卡结论不同（不同化合物/不同结论）→ 忽略提示，用带化合物名的独立标题重新 "
        "write_experience_card 新建；禁止把不同化合物的结论覆盖式合并进同一卡，"
        "禁止二选一丢结论；\n"
        "(3) 如果你在本次解析中检索/读取过记忆（旧卡）且其结论被标准答案比对判定，"
        "请对该卡调用 update_memory 反馈，判定三态："
        "结论被否定 → result=\"failure\"，evidence 必须写明\"<比对失败的具体字段>，"
        "来源：标准答案/技能知识\"；结论被验证 → result=\"success\"；"
        "证据不足 → result=\"unknown\"；\n"
        "(4) 最后简要报告记忆工具的实际返回结果。"
    )


def _request_with_retry(fn, attempts: int = 3, base_delay: float = 1.0,
                        retry_errors=(requests.exceptions.ConnectionError,),
                        retry_status=(502, 503, 504)) -> requests.Response:
    """指数退避 HTTP 重试：仅重试可安全重试的失败。

    - retry_errors（连接错误）：连接未建立，请求必然未送达，可安全重试
    - retry_status（5xx）：服务端未处理请求，可安全重试
    - 不重试 Timeout：语义模糊（消息可能已送达，重试会重复提交污染会话）
    """
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            resp = fn()
            if resp.status_code in retry_status and attempt < attempts - 1:
                time.sleep(base_delay * (2 ** attempt))
                continue
            return resp
        except retry_errors as exc:
            last_exc = exc
            if attempt < attempts - 1:
                time.sleep(base_delay * (2 ** attempt))
    assert last_exc is not None
    raise last_exc


class WebBatchClient:
    """web 后端 HTTP 客户端：每条谱图一个 web 会话，过程在前端可见。

    - 会话创建后保留在 web 历史里（前端可切回查看/续聊）
    - 每轮 chat 用快照轮询等待完成（chat_running 由服务端透传）
    - final_answer 按 seq 过滤：只取本轮 chat 提交之后产生的那条，
      排除会话初始化（bootstrap）时的开场回答
    """

    def __init__(self, base_url: str, poll_interval: float = 2.0):
        self.base_url = base_url.rstrip("/")
        self.poll_interval = poll_interval

    def create_session(self, memory: str, workspace: str, agent_names: list[str], sandbox: bool = False) -> str:
        resp = _request_with_retry(lambda: requests.post(
            f"{self.base_url}/api/session",
            json={
                "selected_agent_names": agent_names,
                "workspace": workspace,
                "memory": memory,
                "use_auto_workspace": False,
                "sandbox": sandbox,
            },
            timeout=60,
        ))
        if resp.status_code != 200:
            raise RuntimeError(f"创建会话失败 ({resp.status_code}): {resp.text}")
        return str(resp.json()["session_id"])

    def delete_session(self, session_id: str) -> None:
        """删除历史会话（内存+磁盘）。格式错误重试时清掉本次聊天记录。

        删除是尽力而为的清理：404（会话已不存在）、连接失败、5xx 都容忍，
        不影响主流程。
        """
        try:
            resp = _request_with_retry(lambda: requests.delete(
                f"{self.base_url}/api/history/{session_id}", timeout=30,
            ))
            if resp.status_code not in (200, 404):
                print(f"  [warn] 删除会话 {session_id} 失败 "
                      f"({resp.status_code})，忽略", flush=True)
        except Exception as exc:
            print(f"  [warn] 删除会话 {session_id} 异常: {exc}，忽略", flush=True)

    def compress_session(self, session_id: str) -> None:
        """压缩会话：把长对话压缩为 system/user/assistant 三段摘要后替换。

        服务端在 chat 前按 last_usage.total_tokens/max_model_len ≥ 0.9 拒绝
        新消息（409 "Token usage is above 90%..."），学习轮续聊前调用。
        """
        resp = _request_with_retry(lambda: requests.post(
            f"{self.base_url}/api/session/{session_id}/compress", timeout=120,
        ))
        if resp.status_code != 200:
            raise RuntimeError(f"压缩会话失败 ({resp.status_code}): {resp.text}")

    def token_ratio(self, session_id: str) -> float | None:
        """主会话当前 token 占用比 total_tokens / max_model_len（快照推算）。"""
        try:
            snap = self.snapshot(session_id)
        except Exception:
            return None
        usage = snap.get("main_agent_last_usage") or {}
        total = usage.get("total_tokens")
        max_len = usage.get("max_model_len")
        if not isinstance(total, int) or not isinstance(max_len, int) or max_len <= 0:
            return None
        return float(total) / float(max_len)

    def chat(self, session_id: str, message: str) -> int:
        """提交一条消息，返回提交前的 event_seq（提取结果时按它过滤）。

        用提交前快照而不是提交后：任务可能秒级完成（回答已写入事件流），
        提交后快照会把回答计入 since_seq 而滤掉——提交前快照没有此竞态，
        本轮所有新事件（user_message/assistant_message）seq 必然更大。
        """
        before = int(self.snapshot(session_id).get("event_seq") or 0)
        resp = _request_with_retry(lambda: requests.post(
            f"{self.base_url}/api/session/{session_id}/chat",
            json={"message": message},
            timeout=60,
        ))
        if resp.status_code != 200:
            raise RuntimeError(f"提交消息失败 ({resp.status_code}): {resp.text}")
        return before

    def snapshot(self, session_id: str) -> dict:
        resp = _request_with_retry(
            lambda: requests.get(f"{self.base_url}/api/session/{session_id}", timeout=30),
            retry_errors=(requests.exceptions.ConnectionError,
                          requests.exceptions.Timeout),
        )
        if resp.status_code != 200:
            raise RuntimeError(f"读取会话快照失败 ({resp.status_code}): {resp.text}")
        return resp.json()

    def wait_until_idle(self, session_id: str, timeout: float) -> dict:
        """轮询到本轮任务结束（chat_running=False）；超时先 abort 再抛错。"""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            snap = self.snapshot(session_id)
            # 键缺失视为仍在运行：防止服务端漏传键时读到未完成的空回答就放行
            if snap.get("chat_running") is False:
                return snap
            time.sleep(self.poll_interval)
        try:
            requests.post(f"{self.base_url}/api/session/{session_id}/chat/abort", timeout=30)
        except Exception:
            pass
        raise TimeoutError(f"chat 超时（>{timeout:.0f}s），已发送中止请求")

    @staticmethod
    def extract_final_answer(snap: dict, since_seq: int) -> str:
        """取 seq > since_seq 的最后一条模型回答内容（本轮的真实回答）。

        正常完成轮的事件类型是 ``assistant_message``（abort 分支才是
        ``final_answer``，内容为哨兵文本，不能作为解谱结果）。
        """
        last = ""
        for event in snap.get("events") or []:
            if str(event.get("type") or "") != "assistant_message":
                continue
            try:
                seq = int(event.get("seq") or 0)
            except (TypeError, ValueError):
                seq = 0
            if seq <= since_seq:
                continue
            content = str((event.get("payload") or {}).get("content") or "").strip()
            if content:
                last = content
        return last


def _load_completed(jsonl_path: Path) -> set[str]:
    completed: set[str] = set()
    if not jsonl_path.exists():
        return completed
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        completed_ok = (
            item.get("match_overall") is True
            or item.get("learning_status") in {"completed", "disabled"}
        )
        if item.get("status") == "ok" and completed_ok and item.get("record_key"):
            completed.add(str(item["record_key"]))
    return completed


def _write_csv(jsonl_path: Path, csv_path: Path) -> None:
    rows = []
    if jsonl_path.exists():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    fields = [
        "record_key", "compound", "parentmass", "ionization", "peak_count",
        "session_id", "status", "elapsed_seconds", "error",
        "predicted_molecular_formula", "predicted_mother_core",
        "predicted_substituent_count", "predicted_substituent_position",
        "predicted_smiles",
        "match_molecular_formula", "match_mother_core", "match_substituent_count",
        "match_substituent_position", "match_smiles",
        "compared_field_count", "match_overall",
        "judge_status", "judge_reason", "judge_error", "judge_output",
        "learning_status", "learning_error",
        "model_output", "learning_output",
        "reference_smiles", "reference_mother_core",
        "reference_substituent_count", "reference_substituent_position",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量运行 MS/MS 解谱（web 模式：结果同步进前端历史）")
    parser.add_argument("input", help="UTF-8 CSV；第一列 input 为谱图，其余列为标准答案")
    parser.add_argument("--mode", choices=("multi", "single"), default="multi",
                        help="multi=多智能体（默认），single=单智能体")
    # web 模式下由服务端持有 API key 与会话配置，本地 config 不再读取；
    # 保留参数仅为命令行兼容（旧脚本直接调用可不改命令）。
    parser.add_argument("--config", default="config/default.py")
    parser.add_argument("--sub-agent-spec", default="config/default_sub_agents.json")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000",
                        help="web 服务地址（先启动 macfin/web/app.py），默认 http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="并发会话数；每张谱图一个 web 会话（前端可查看/续聊）")
    parser.add_argument("--timeout", type=float, default=600,
                        help="单轮 chat 等待上限（秒），超时向服务端发 abort 请求")
    parser.add_argument("--output-dir", default="result/batch")
    parser.add_argument("--memory", default="memory")
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--max-print-chars", type=int, default=1200)
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条；0 表示全部")
    parser.add_argument("--deduplicate", action="store_true", help="按 compound ID 去重；默认逐行全部处理")
    parser.add_argument("--no-resume", action="store_true", help="不读取既有 JSONL 断点")
    parser.add_argument("--no-learn", action="store_true", help="答案不一致时只记录，不写入记忆")
    parser.add_argument("--sandbox", action="store_true",
                        help="沙箱模式：不读取经验卡（记忆检索禁用），学习写入照常")
    parser.add_argument(
        "--print-details",
        action="store_true",
        help="逐条打印预测、标准答案、匹配结果和纠错学习输出",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def _resolve_local(project_root: Path, path_text: str) -> Path:
    path = Path(path_text).expanduser()
    return path.resolve() if path.is_absolute() else (project_root / path).resolve()


def _run_record(
    client: WebBatchClient,
    judge_config,
    record: SpectrumRecord,
    workspace: Path,
    memory: Path,
    agent_names: list[str],
    args: argparse.Namespace,
) -> dict:
    """单张谱图：建一个 web 会话 → 解谱 → 必要时纠错学习。

    会话保留在 web 服务端（前端历史可查看/续聊），因此并发安全：
    每条记录独立会话、独立线程，互不共享状态。
    """
    row = {
        **asdict(record),
        "peak_count": len(record.peaks),
        "session_id": "",
        "status": "error",
        "elapsed_seconds": 0.0,
        "error": "",
        "model_output": "",
        "predicted_molecular_formula": "",
        "predicted_mother_core": "",
        "predicted_substituent_count": "",
        "predicted_substituent_position": "",
        "predicted_smiles": "",
        "match_molecular_formula": None,
        "match_mother_core": None,
        "match_substituent_count": None,
        "match_substituent_position": None,
        "match_smiles": None,
        "compared_field_count": 0,
        "match_overall": None,
        "judge_status": "not_needed",
        "judge_reason": "",
        "judge_error": "",
        "judge_output": "",
        "learning_status": "not_needed",
        "learning_error": "",
        "learning_output": "",
    }
    row.pop("peaks", None)
    row.pop("instruction", None)
    started = time.monotonic()
    try:
        row["session_id"] = client.create_session(str(memory), str(workspace), agent_names, args.sandbox)
        # 记录提交时刻的 event_seq：bootstrap 开场回答（更早的 seq）不算本轮结果
        since_seq = client.chat(row["session_id"], build_query(record))
        snapshot = client.wait_until_idle(row["session_id"], args.timeout)
        model_output = client.extract_final_answer(snapshot, since_seq)
        predicted = parse_batch_result(model_output)
        # 格式错误守卫 + 一次重试：只把"真格式错误"视为格式错误——<batch_result>
        # 标签缺失/JSON 解析失败/分子式或母核为空（模型偶发漏输出标签时）。重试方式 =
        # 删除本次会话（清掉错误聊天记录，模型不会看到自己上次的乱写而顺着编），
        # 重新创建会话从头解谱。重试后仍格式错误才 skipped+抛错 → 行 error → resume 自动重跑。
        # 位置/SMILES 语义空值（模型遵守提示词"确无候选可列时填空"）不放行判格式错误：
        # 直接放行进 judge（规则 4 候选集合判定 / 空值按 null 处理），失败进学习轮沉淀
        # 经验卡——避免 0121195 案例"白删会话重跑 3 分钟且结果一样"。
        required = ("molecular_formula", "mother_core")
        row["model_output"] = model_output
        format_ok = model_output.strip() and all(
            predicted[f].strip() for f in required
        )
        if not format_ok:
            client.delete_session(row["session_id"])
            row["session_id"] = client.create_session(
                str(memory), str(workspace), agent_names, args.sandbox
            )
            since_seq = client.chat(row["session_id"], build_query(record))
            snapshot = client.wait_until_idle(row["session_id"], args.timeout)
            model_output = client.extract_final_answer(snapshot, since_seq)
            row["model_output"] = model_output
            predicted = parse_batch_result(model_output)
            format_ok = model_output.strip() and all(
                predicted[f].strip() for f in required
            )
        if not format_ok:
            client.delete_session(row["session_id"])
            row["judge_status"] = "skipped"
            raise RuntimeError(
                "模型回答为空或关键字段缺失（删除会话重新解谱后仍失败），跳过 Judge"
            )
        row.update({
            "predicted_molecular_formula": predicted["molecular_formula"],
            "predicted_mother_core": predicted["mother_core"],
            "predicted_substituent_count": predicted["substituent_count"],
            "predicted_substituent_position": predicted["substituent_position"],
            "predicted_smiles": predicted["smiles"],
        })
        # 独立 DeepSeek Judge：无工具、无记忆、无解谱 Agent 系统提示词。
        # 标准答案只发送给 Judge，不会泄漏给首次解谱会话。
        row["judge_status"] = "running"
        try:
            judgment, row["judge_output"] = judge_prediction(
                build_judge(judge_config), record, predicted
            )
        except Exception as judge_exc:
            row["judge_status"] = "error"
            row["judge_error"] = f"{type(judge_exc).__name__}: {judge_exc}"
            raise

        match_map = {
            item["field"]: item["match"]
            for item in judgment.get("field_matches", []) if isinstance(item, dict)
        }
        row.update({
            "match_molecular_formula": match_map.get("molecular_formula"),
            "match_mother_core": match_map.get("mother_core"),
            "match_substituent_count": match_map.get("substituent_count"),
            "match_substituent_position": match_map.get("substituent_position"),
            "match_smiles": match_map.get("smiles"),
            "match_overall": judgment.get("overall_match"),
            "compared_field_count": sum(
                value is not None for value in match_map.values()
            ),
            "judge_reason": str(judgment.get("reason") or ""),
            "judge_status": "completed",
        })

        # 学习轮触发：判错（False）走纠错学习（失败卡+正确字段经验卡）；
        # 全对（True）走成功经验沉淀（只写 EXPERIENCE 卡，不写失败卡）——
        # 训练场景需要正样本沉淀；judge 无法判定（None）不学习。
        if row["match_overall"] is False:
            learning_query = build_learning_query(record, predicted, judgment)
        elif row["match_overall"] is True:
            learning_query = build_success_query(record, predicted, judgment)
        else:
            learning_query = None
        if learning_query is not None:
            if args.no_learn:
                row["learning_status"] = "disabled"
            else:
                row["learning_status"] = "running"
                try:
                    # 学习轮直接以纠错提示词续聊：会话上下文已在 web 端保留
                    # 409 防护：token 占用 ≥85% 先压缩会话（服务端 ≥90% 拒绝续聊）
                    ratio = client.token_ratio(row["session_id"])
                    if ratio is not None and ratio >= 0.85:
                        print(f"  [learn] {row['compound']} token 占用 {ratio:.0%}，"
                              f"先压缩会话再学习", flush=True)
                        client.compress_session(row["session_id"])
                    try:
                        since_seq = client.chat(
                            row["session_id"], learning_query
                        )
                    except RuntimeError as chat_exc:
                        # 兜底：预判漏掉/竞态仍触发 409 时，压缩后重试一次
                        if "Token usage is above 90%" in str(chat_exc):
                            print(f"  [learn] {row['compound']} 触发 409，压缩会话后重试",
                                  flush=True)
                            client.compress_session(row["session_id"])
                            since_seq = client.chat(
                                row["session_id"], learning_query
                            )
                        else:
                            raise
                    snapshot = client.wait_until_idle(row["session_id"], args.timeout)
                    row["learning_output"] = client.extract_final_answer(snapshot, since_seq)
                    row["learning_status"] = "completed"
                except Exception as learning_exc:
                    row["learning_status"] = "error"
                    row["learning_error"] = f"{type(learning_exc).__name__}: {learning_exc}"
        row["status"] = "ok"
    except Exception as exc:  # 单条失败不终止整个批次
        row["error"] = f"{type(exc).__name__}: {exc}"
        # 解谱轮超时/会话失败发生在 Judge 之前：judge_status 残留 not_needed 会
        # 误导统计，标 skipped 表明"本轮没有可判定的预测"
        if isinstance(exc, TimeoutError) and row.get("judge_status") == "not_needed":
            row["judge_status"] = "skipped"
    row["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return row


def _print_details(row: dict) -> None:
    print("  [预测结果]", flush=True)
    print(f"    分子式:       {row['predicted_molecular_formula'] or '(未提取到)'}", flush=True)
    print(f"    母核:         {row['predicted_mother_core'] or '(未提取到)'}", flush=True)
    print(f"    取代基:       {row['predicted_substituent_count'] or '(未提取到)'}", flush=True)
    print(f"    取代基位置:   {row['predicted_substituent_position'] or '(未提取到)'}", flush=True)
    print(f"    SMILES:       {row['predicted_smiles'] or '(未提取到)'}", flush=True)
    print("  [标准答案]", flush=True)
    print(f"    SMILES:       {row['reference_smiles'] or '(未提供)'}", flush=True)
    print(f"    母核:         {row['reference_mother_core'] or '(未提供)'}", flush=True)
    print(f"    取代基:       {row['reference_substituent_count'] or '(未提供)'}", flush=True)
    print(f"    取代基位置:   {row['reference_substituent_position'] or '(未提供)'}", flush=True)
    print("  [逐项比较]", flush=True)
    print(f"    母核一致:     {row['match_mother_core']}", flush=True)
    print(f"    取代基一致:   {row['match_substituent_count']}", flush=True)
    print(f"    位置一致:     {row['match_substituent_position']}", flush=True)
    print(f"    总体一致:     {row['match_overall']}", flush=True)
    print(f"  [Judge] {row['judge_status']} | {row['judge_reason']}", flush=True)
    if row["judge_error"]:
        print(f"    Judge错误: {row['judge_error']}", flush=True)
    print(f"  [学习状态] {row['learning_status']}", flush=True)
    if row["learning_error"]:
        print(f"    学习错误: {row['learning_error']}", flush=True)
    if row["learning_output"]:
        print("  [学习与记忆写入结果]", flush=True)
        print(row["learning_output"].strip(), flush=True)
    print("  [完整解谱回答]", flush=True)
    print(row["model_output"].strip() or "(空)", flush=True)
    print("  " + "=" * 72, flush=True)


def main() -> None:
    args = parse_args()
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from main_multi_agent import _load_sub_agent_specs
    from macfin.utils import load_config

    project_root = Path(__file__).resolve().parent
    config_path = _resolve_local(project_root, args.config)
    judge_config = load_config(str(config_path))
    if not getattr(judge_config, "api_key", ""):
        raise RuntimeError(
            "DeepSeek Judge 缺少 DEEPSEEK_API_KEY；请 export 后重新运行"
        )
    input_path = Path(args.input).expanduser().resolve()
    output_dir = _resolve_local(project_root, args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = output_dir / "results.jsonl"
    csv_path = output_dir / "results.csv"

    if input_path.suffix.lower() != ".csv":
        raise ValueError("输入文件必须是 .csv 格式")
    records = parse_csv_text(input_path.read_text(encoding="utf-8-sig"))
    # 防御：输入若带 >inchi 元数据行（标准答案结构标识），绝不进模型 prompt——
    # build_query 已不拼接，这里仅告警提示数据源混入了标准答案标识
    leaked = [r.compound for r in records if r.inchi]
    if leaked:
        print(f"[WARN] 输入含 InChI 元数据（{len(leaked)} 条：{', '.join(leaked[:5])}）"
              "——已不进入模型 prompt，仅保留在 JSONL 供追溯；建议从数据源剔除")
    if args.deduplicate:
        unique: dict[str, SpectrumRecord] = {}
        for record in records:
            unique.setdefault(record.compound, record)
        records = list(unique.values())
    if args.limit > 0:
        records = records[:args.limit]
    completed = set() if args.no_resume else _load_completed(jsonl_path)

    # workspace/memory 目录仍在本地创建：web 服务端要求传入路径真实存在，
    # 且本次运行产生的临时文件保留在 batch 输出目录里供前端文件工具查看。
    run_stamp = datetime.now().strftime("run_%Y%m%d_%H%M%S")
    runtime_dir = output_dir / run_stamp
    workspace = runtime_dir / "workspace"
    memory = _resolve_local(project_root, args.memory)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    workspace.mkdir(parents=True, exist_ok=True)
    memory.mkdir(parents=True, exist_ok=True)

    # 会话子智能体选择：multi 用 spec 里的全部 agent；single 退化为 spectrum_agent
    # （web 的 create_session 要求至少选一个子智能体）
    if args.mode == "multi":
        specs = _load_sub_agent_specs(str(project_root), args.sub_agent_spec)
        agent_names = [str(spec["name"]) for spec in specs]
    else:
        agent_names = ["spectrum_agent"]
    if not agent_names:
        raise ValueError("未找到任何子智能体配置（sub-agent-spec 为空）")

    client = WebBatchClient(args.base_url)
    pending = [record for record in records if record.record_key not in completed]
    print(f"[Batch] 解析到 {len(records)} 条，待运行 {len(pending)} 条；"
          f"web={args.base_url} 并发={args.concurrency} 模式={args.mode}")
    if pending:
        # 每条谱图一个独立会话，web 前端可实时看到所有会话在跑；
        # 写结果统一回到主线程，保证 jsonl/csv 追加不交错。
        with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
            futures = [
                pool.submit(
                    _run_record, client, judge_config, record,
                    workspace, memory, agent_names, args,
                )
                for record in pending
            ]
            for index, future in enumerate(as_completed(futures), 1):
                row = future.result()
                with jsonl_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                _write_csv(jsonl_path, csv_path)
                print(
                    f"[{index}/{len(pending)}] {row['record_key']} -> {row['status']} | "
                    f"match={row['match_overall']} | learning={row['learning_status']} "
                    f"({row['elapsed_seconds']}s)",
                    flush=True,
                )
                if args.print_details:
                    _print_details(row)
    else:
        _write_csv(jsonl_path, csv_path)

    print(f"[Done] JSONL: {jsonl_path}")
    print(f"[Done] CSV:   {csv_path}")


if __name__ == "__main__":
    main()
