"""Stage E: 文字优先裁决 (text-first adjudication)

规则 (用户定义):
  1. 正文为基础 —— 书里正文文字 (含图题 caption) 描述的信息全部采用, 来源 = text
  2. 新的就补充 —— VLM / 图内标注 / MolScribe 提供正文没有的信息 → 补充, 标来源
  3. 矛盾就不采用 —— 与正文直接冲突的部分 → 剔除 (记录 rejected + 原因)

输入: result/extract_pipeline/knowledge_database.json (Stage D 融合库)
输出: result/extract_pipeline/final_database.json (文字优先裁决版)

用法: env LD_LIBRARY_PATH=/root/miniconda3/lib python3 extract_pipeline/stageE_text_first.py
"""
import json
import os
import re

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.join(HERE, "..", "result", "extract_pipeline")
PDF = "/root/gamstek/agent/Interpretation of MS-MS Mass Spectra of Drugs and Pesticides - PDF Room.pdf"
DB = os.path.join(PIPE, "knowledge_database.json")
OUT = os.path.join(PIPE, "final_database.json")

# ---------------------------------------------------------------- 正文引擎

# 常见中性丢失名称 → 质量 (用于把正文丢失名/组成归一化为质量)
KNOWN_LOSS = {
    "water": 18.0, "h2o": 18.0, "ethenone": 42.0, "ketene": 42.0,
    "methyl isocyanate": 57.0, "methylisocyanate": 57.0,
    "methanol": 32.0, "ethanol": 46.0, "ammonia": 17.0, "carbon monoxide": 28.0,
    "carbon dioxide": 44.0, "hcl": 36.0, "hydrogen chloride": 36.0,
    "hydrogen sulfide": 34.0, "methanethiol": 48.0, "ch3sh": 48.0,
    "propene": 42.0, "propylene": 42.0, "butene": 56.0, "butylene": 56.0,
    "acetic acid": 60.0, "methylcarbamic acid": 75.0, "ch3nhcooh": 75.0,
}
ATOM_MASS = {"C": 12.0, "H": 1.00783, "N": 14.00307, "O": 15.99491,
             "S": 31.97207, "P": 30.97376, "Cl": 34.96885, "F": 18.99840, "Br": 78.91834}

TERM_WORDS = ["ortho-effect", "ortho effect", "h-rearrangement", "h rearrangement",
              "charge migration", "charge retention", "inductive cleavage",
              "mclafferty", "retro-diels", "rda", "alpha-cleavage", "alpha cleavage",
              "complementary ion", "direct cleavage", "neutral loss", "charge-remote"]

def formula_mass(s):
    """'H2C===C===O' -> 42.0 (元素组成 → 单同位素质量)"""
    s2 = re.sub(r"[^A-Za-z0-9]", "", s)
    els = re.findall(r"([A-Z][a-z]?)(\d*)", s2)
    if not els:
        return None
    m = 0.0
    for el, n in els:
        if el not in ATOM_MASS:
            return None
        m += ATOM_MASS[el] * (int(n) if n else 1)
    return round(m, 1)

def loss_mass_da(name, comp=None):
    """丢失 → 质量 Da (名称字典优先, 其次组成式)"""
    if comp:
        m = formula_mass(comp)
        if m:
            return m
    key = name.strip().lower().replace("(", "").replace(")", "")
    return KNOWN_LOSS.get(key)

def body_text_for_figure(doc, page_idx, fig_number, span=1):
    """在图的所在页 ±span 页正文里找引用 'Figure N' 的段落 (排除 caption block)

    返回: (正文文本, 图题 caption) 或 (None, caption)
    """
    caption = ""
    refs = [re.compile(rf"fig(?:ure)?\.?s?\s+{re.escape(fig_number)}\b", re.I),
            re.compile(rf"fig(?:ure)?\.?s?\s+{re.escape(fig_number)}(\w|\.\d|\b)", re.I)]
    for p in range(max(0, page_idx - span), min(doc.page_count, page_idx + span + 1)):
        page = doc[p]
        blocks = page.get_text("blocks")
        text = ""
        for b in blocks:
            bt = b[4].replace("\n", " ")
            if re.match(r"^\s*FIGURE\s+\d", bt):
                if not caption:
                    caption = bt.strip()[:300]
                continue  # 跳过 caption block (正文搜索排除)
            text += bt + "\n"
        low = text.lower()
        for rx in refs:
            m = rx.search(low)
            if m:
                s = max(0, m.start() - 700)
                e = min(len(text), m.end() + 700)
                return text[s:e], caption.strip()
    return None, caption.strip()

def parse_cleavage_text(text):
    """从正文段落解析裂解信息

    -> {"neutral_losses": [{mass_da, name, composition, quote}],
        "mz_mentions": [str],
        "terms": [str],
        "bonds": [str]}
    """
    losses, mz_mentions, terms, bonds = [], [], [], []
    # --- 中性丢失 ---
    # 1) "loss of 57 Da (methyl isocyanate, CH3N===C===O)" / "loss(es) of 42 Da"
    for m in re.finditer(r"loss(?:es)? of (\d+(?:\.\d+)?)\s*(?:Da|u)?\s*(?:\(([^)]{1,80})\))?", text, re.I):
        mass = float(m.group(1))
        comp = m.group(2)
        rec = {"mass_da": round(mass, 1), "quote": m.group(0).strip()}
        if comp:
            cm = re.search(r"\(([^()]*?)\)\s*$", m.group(0)) or re.search(r"([A-Z][a-z]?[\d=·]*(?:[=·][A-Za-z][\d=·]*)+)", comp)
            if cm:
                rec["composition"] = cm.group(1).replace("===", "=").replace("==", "=")
        losses.append(rec)
    # 2) "loss of ethenone (H2C===C===O)" / "primary loss of water"
    #    非贪婪 + 边界前瞻: 停在 "(" 或 词边界 处, 避免截断
    for m in re.finditer(r"(?:primary |characteristic |consecutive )?loss(?:es)? of ([A-Za-z][A-Za-z ()'’-]{0,40}?)(?=\s*\(|[\s,.;:)]|$)", text, re.I):
        name = m.group(1).strip().rstrip(",")
        # 后随括号则单独抓组成
        comp_m = re.match(r"\s*\(([^()]{1,50})\)", text[m.end():])
        comp = comp_m.group(1) if comp_m else None
        if not name or len(name) > 40:
            continue
        if any(l["quote"] == m.group(0).strip() for l in losses):
            continue
        rec = {"name": name, "quote": m.group(0).strip()}
        if comp:
            rec["composition"] = comp.strip("()").replace("===", "=").replace("==", "=")
        mass = loss_mass_da(name, rec.get("composition"))
        if mass:
            rec["mass_da"] = mass
        losses.append(rec)
    # --- 正文 m/z 提及 ---
    for m in re.finditer(r"m/z\s*(\d{2,4})", text, re.I):
        if m.group(1) not in mz_mentions:
            mz_mentions.append(m.group(1))
    # --- 机制词 ---
    low = text.lower()
    for t in TERM_WORDS:
        if t in low and t not in terms:
            terms.append(t)
    # --- 键断裂 "cleavage of the C–O bond" ---
    for m in re.finditer(r"cleavage of (?:the )?(?:C|N|O|S|P)[–-](?:C|N|O|S|P)[a-z]* bond", text, re.I):
        if m.group(0).lower() not in bonds:
            bonds.append(m.group(0))
    return {"neutral_losses": losses, "mz_mentions": mz_mentions, "terms": terms, "bonds": bonds}

# ---------------------------------------------------------------- 裁决

def vlm_losses(entry, parent_mz):
    """从 VLM fragment_ions + 母离子推导 VLM 报告的丢失质量列表 [(loss_da, vlm_mz)]"""
    out = []
    if not parent_mz:
        return out
    for ion in (entry.get("vlm") or {}).get("fragment_ions") or []:
        mz = str(ion.get("mz", "")).strip()
        if not mz or not re.fullmatch(r"\d{2,4}(?:\.\d+)?", mz):
            continue
        try:
            out.append((round(parent_mz - float(mz), 1), mz))
        except ValueError:
            continue
    return out

def normalize_mz(s):
    return re.sub(r"[^0-9.]", "", str(s)).split(".")[0]  # "180.2" -> "180"

def adjudicate(entry, body, parsed):
    """文字优先裁决. 返回 {final, supplements, rejected}"""
    text_mz = entry["cross_validation"]["text_mz"]          # 图内标注 (PDF 文字层)
    body_mz = parsed["mz_mentions"]                          # 正文 m/z
    text_losses = parsed["neutral_losses"]                   # 正文丢失
    vlm_mz_raw = entry["cross_validation"]["vlm_mz"]         # VLM m/z (已归一)
    vlm_ions = (entry.get("vlm") or {}).get("fragment_ions") or []
    parent = entry["text_layer"]["parent_ions_mzh"]
    parent_mz = float(parent[0]) if parent else None

    # ---------- 1. 基础: 正文 ----------
    base = {
        "source": "text",
        "caption": entry["text_layer"]["caption"],
        "body_text": body,
        "neutral_losses": text_losses,
        "mz": sorted(set(text_mz + body_mz)),      # 正文 + 图内标注 (同为文字层, 均为真值)
        "terms": parsed["terms"],
        "bonds": parsed["bonds"],
    }

    # ---------- 2. 补充: VLM ----------
    supp_vlm_ions, rejected = [], []
    text_loss_das = [l["mass_da"] for l in text_losses if l.get("mass_da")]
    vlm_losses_list = vlm_losses(entry, parent_mz) if parent_mz else []
    pairs = zip(vlm_ions, vlm_losses_list) if parent_mz else ((i, None) for i in vlm_ions)
    for ion, loss in pairs:
        loss_da = loss[0] if loss else None
        norm = normalize_mz(ion.get("mz", ""))
        corrob = None
        if norm and norm in set(text_mz) | set(body_mz):
            corrob = "matches_text"
        elif loss_da and text_loss_das:
            close = [d for d in text_loss_das if abs(d - loss_da) <= 3]
            if close:
                corrob = "matches_text_loss"
            else:
                # 与正文丢失矛盾 (正文明确列出丢失, VLM 报了不同的) -> 不采用
                rejected.append({"item": ion, "vlm_loss_da": loss_da,
                                 "reason": f"与正文丢失 {text_loss_das} Da 矛盾"})
                continue
        if corrob is None and text_mz and len(text_mz) >= 3 and norm and norm not in text_mz:
            # 该图有丰富真值标注而 VLM 报的不在 → 无正文佐证, 低可信补充
            corrob = "unverified"
        if corrob is None:
            corrob = "vlm_only"
        supp_vlm_ions.append({"ion": ion, "mz": norm, "loss_da": loss_da, "evidence": corrob})

    # ---------- 3. 汇总 ----------
    return {
        "figure": entry["file"], "page": entry["page"], "section": entry["section"],
        "kind": entry["kind_gt"],
        "text_basis": base,
        "supplements": {
            "vlm_ions": supp_vlm_ions,
            "vlm_fragmentation": entry["vlm"].get("fragmentation_type"),
            "vlm_pathway": entry["vlm"].get("pathway"),
            "ocsr": {k: entry["ocsr"].get(k) for k in ("smiles", "confidence", "rdkit_ok", "formula", "mw")},
            "markers": entry["markers"],
        },
        "rejected": rejected,
        "evidence_count": {"text": len(base["mz"]) + len(text_losses),
                           "supplements": len(supp_vlm_ions),
                           "rejected": len(rejected)},
    }

def main():
    doc = pymupdf.open(PDF)
    db = json.load(open(DB))
    figures = db["figures"]
    out_figs = []
    stats = {"with_body_text": 0, "with_caption": 0, "total_rejected": 0, "with_supplements": 0}
    for i, f in enumerate(figures):
        cap = f["text_layer"]["caption"]
        fig_number = None
        mn = re.search(r"FIGURE\s+(\d+(?:\.\d+)?)", cap, re.I)
        if mn:
            fig_number = mn.group(1)
        body = None
        parsed = {"neutral_losses": [], "mz_mentions": [], "terms": [], "bonds": []}
        if fig_number:
            body, cap2 = body_text_for_figure(doc, f["page"] - 1, fig_number)
            if cap2:
                cap = cap2
        if body:
            parsed = parse_cleavage_text(body)
            stats["with_body_text"] += 1
        if cap:
            stats["with_caption"] += 1
        res = adjudicate(f, body, parsed)
        # 用裁决后的 caption 回填
        res["text_basis"]["caption"] = cap
        stats["total_rejected"] += res["evidence_count"]["rejected"]
        if res["evidence_count"]["supplements"]:
            stats["with_supplements"] += 1
        out_figs.append(res)
        if (i + 1) % 50 == 0:
            print(f"  {i+1}/{len(figures)}")

    final = {"adjudication": "text_first: 正文为基础, 新信息补充, 矛盾剔除",
             "figures": out_figs, "stats": stats}
    json.dump(final, open(OUT, "w"), ensure_ascii=False, indent=1)
    print(f"[StageE] → {OUT} | {len(out_figs)} 图")
    print(f"[StageE] 有正文段落证据 {stats['with_body_text']}, 有图题 {stats['with_caption']}, "
          f"VLM补充 {stats['with_supplements']}, 矛盾剔除 {stats['total_rejected']}")

if __name__ == "__main__":
    main()
