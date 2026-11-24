"""从 final_database.json 生成 skill 的图级证据文件 (fold-in 数据层)

输出: skills/msms-decode/figures/fig-chXX.md
每张图一行紧凑记录, 含: 图号/页码/类型/正文丢失/m/z/机制词/SMILES/裁决状态

用法: env LD_LIBRARY_PATH=/root/miniconda3/lib python3 extract_pipeline/build_skill_figures.py
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.join(HERE, "..", "result", "extract_pipeline")
SKILL = os.path.join(HERE, "..", "skills", "msms-decode")
FIGDIR = os.path.join(SKILL, "figures")

KIND_CN = {"structure": "结构式", "labeled": "标注谱图", "spectrum": "纯谱图"}

def fig_number(caption):
    m = re.search(r"FIGURE\s+(\d+\.\d+)", caption or "", re.I)
    return m.group(1) if m else None

def row(f):
    """一张图 → 一行 markdown"""
    tb = f["text_basis"]
    sup = f["supplements"]
    bits = []
    # 丢失 (过滤冠词/单字母噪声)
    STOP = {"a", "an", "the", "of", "to", "it"}
    losses = []
    for l in tb["neutral_losses"]:
        s = l.get("name") or ""
        if s.lower() in STOP or len(s) < 2:
            continue
        if l.get("mass_da"):
            s += (f"({l['mass_da']:.0f}Da)" if s else f"{l['mass_da']:.0f}Da")
        elif l.get("composition"):
            s += f"({l['composition']})"
        if s:
            losses.append(s)
    # m/z (过滤 >2000 的标尺/刻度噪声, LC-MS 小分子范围)
    mz_ok = [m for m in tb["mz"] if 14 <= int(m) <= 2000]
    mzs = ",".join(sorted(set(mz_ok), key=int)) if mz_ok else "—"
    # SMILES (过滤 MolScribe 对谱图的碎片输出: 含 * 或过长)
    ocsr = sup["ocsr"]
    sm = ""
    if ocsr.get("smiles") and ocsr.get("rdkit_ok"):
        s = ocsr["smiles"]
        if "*" in s or len(s) > 120:
            s = ""  # 垃圾输出不显示
        else:
            if len(s) > 60:
                s = s[:57] + "..."
            sm = f" | SMILES {s} (conf {ocsr.get('confidence') or 0:.2f})"
    # 裁决标记
    rej = len(f["rejected"])
    vlm = len(sup["vlm_ions"])
    ev = "✔正文" if (tb["neutral_losses"] or tb["mz"]) else ""
    if vlm:
        ev += "+VLM补充" if ev else "VLM补充"
    if rej:
        ev += f"({rej}剔除)" if ev else f"⚠{rej}剔除"
    markers = f" | 断裂标记{sup['markers']['n']}" if sup["markers"]["n"] else ""
    terms = f" | {','.join(tb['terms'])}" if tb["terms"] else ""
    return (f"- **Fig {fig_number(tb['caption']) or '未编号'}** · p{f['page']} · "
            f"{KIND_CN.get(f['kind'], f['kind'])} · 丢失 {', '.join(losses) if losses else '—'}"
            f" · m/z {mzs}{terms}{markers}{sm} · {ev}")

def main():
    db = json.load(open(os.path.join(PIPE, "final_database.json")))
    figs = db["figures"]
    # 按 section 分组
    groups = {"ch1": [], "ch2": [], "ch3": [], "ch5": []}
    ch4 = []
    for f in figs:
        sec = f["section"].split(":")[0]
        if sec == "ch4":
            ch4.append(f)
        elif sec in groups:
            groups[sec].append(f)
    # ch4 按页码拆两半 (无号图自然按位置落组)
    ch4.sort(key=lambda f: f["page"])
    mid = len(ch4) // 2
    groups["ch4-1"] = ch4[:mid]
    groups["ch4-2"] = ch4[mid:]
    # 按 PDF 页标记拆分边界
    pages = sorted(set(f["page"] for f in ch4))
    cut = max(1, pages[mid // 2] if False else (ch4[mid]["page"] if ch4 else 0))

    os.makedirs(FIGDIR, exist_ok=True)
    manifest = []
    total = 0
    for key in ["ch1", "ch2", "ch3", "ch4-1", "ch4-2", "ch5"]:
        fs = groups.get(key, [])
        title = {"ch1": "Ch1 LC-MS 技术基础 (图 1.x)",
                 "ch2": "Ch2 质谱解析基础 (图 2.x)",
                 "ch3": "Ch3 偶电子离子碎裂规律 (图 3.x)",
                 "ch4-1": "Ch4.1–4.5 药物碎裂 I (图 4.1–4.5, PDF页≤%d)" % cut,
                 "ch4-2": "Ch4.6–4.11 药物碎裂 II (图 4.6–4.11, PDF页>%d)" % cut,
                 "ch5": "Ch5 鉴定策略 (图 5.x)"}[key]
        lines = [f"# {title}", "",
                 f"来源: `result/extract_pipeline/final_database.json` (文字优先裁决, {len(fs)} 图)",
                 "格式: 图号 · 页码 · 类型 · 正文丢失 · m/z · 机制词 · 断裂标记 · SMILES · 裁决状态",
                 "裁决: ✔正文 = 正文/图内标注为真值; VLM补充 = 补充标来源; ⚠n剔除 = n 条矛盾被剔除", ""]
        for f in fs:
            lines.append(row(f))
        lines.append("")
        fp = os.path.join(FIGDIR, f"fig-{key}.md")
        open(fp, "w").write("\n".join(lines))
        manifest.append((key, len(fs), fp))
        total += len(fs)
    print(f"→ {FIGDIR}/ | {total} 图, {len(manifest)} 文件")
    for k, n, fp in manifest:
        print(f"  fig-{k}.md  {n} 图  {os.path.basename(fp)}")

if __name__ == "__main__":
    main()
