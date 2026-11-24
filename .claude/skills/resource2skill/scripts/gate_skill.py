#!/usr/bin/env python3
"""形态 A（Claude Code skill）产物的确定性质检门。

用法: python3 gate_skill.py <skill_dir>
检查五道门中可机械化的部分；冒烟测试按域适配表另跑。
退出码 0=全过, 1=有 FAIL。
"""
import re
import sys
from pathlib import Path

def main(d: Path) -> int:
    fails, warns = [], []
    skills_root = Path.home() / ".claude" / "skills"

    # 门1 完整性: SKILL.md + frontmatter + 关键小节
    sm = d / "SKILL.md"
    if not sm.exists():
        print("FAIL 门1: 缺 SKILL.md"); return 1
    text = sm.read_text(encoding="utf-8")
    fm = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not fm:
        fails.append("门1: SKILL.md 缺 frontmatter")
    else:
        for field in ("name:", "description:"):
            if field not in fm.group(1):
                fails.append(f"门1: frontmatter 缺 {field}")
        desc = re.search(r"description:\s*(.+)", fm.group(1))
        if desc and not re.search(r"必读|触发|使用时机|when", desc.group(1), re.I):
            warns.append("门1: description 未写明触发场景（'…时必读'）")
    if len(text) < 800:
        fails.append(f"门1: SKILL.md 过短 ({len(text)} 字符 < 800)")

    # 门2 溯源: provenance.md 存在且有表行 + 来源标记
    prov = d / "references" / "provenance.md"
    if not prov.exists():
        fails.append("门2: 缺 references/provenance.md")
    else:
        ptext = prov.read_text(encoding="utf-8")
        rows = [l for l in ptext.splitlines() if l.strip().startswith("|") and "---" not in l]
        if len(rows) < 3:
            fails.append(f"门2: 溯源表行数不足 ({len(rows)})")
        if not re.search(r"https?://|t≈|line|行|口播", ptext):
            fails.append("门2: 溯源表缺时间戳/URL/行号类定位信息")

    # 门3 去重: 与已装 skills 的 name 冲突 + description 是否声明边界
    for other in skills_root.iterdir() if skills_root.exists() else []:
        if other.is_dir() and other != d and other.name.lower() == d.name.lower():
            fails.append(f"门3: 与已装 skill 同名: {other}")
    if fm and not re.search(r"分工|边界|不冲突|区别于|错开", text):
        warns.append("门3: 未声明与既有 skill 的边界分工（description 或正文）")

    # 门4 模态一致: SKILL.md 引用的 references/ 文件必须真实存在
    for ref in set(re.findall(r"references/([\w.\-]+\.\w+)", text)):
        if not (d / "references" / ref).exists():
            fails.append(f"门4: SKILL.md 引用的 references/{ref} 不存在")

    # 门5 派生纪律: 可执行件里的 [derived] 必须在溯源表有交代
    for f in (d / "references").glob("*") if (d / "references").exists() else []:
        if f.suffix in {".css", ".js", ".json", ".py"} and "[derived]" in f.read_text(encoding="utf-8", errors="ignore"):
            if prov.exists() and not re.search(r"derived|派生", prov.read_text(encoding="utf-8")):
                fails.append(f"门5: {f.name} 有 [derived] 但溯源表未交代派生项")

    for w in warns:
        print(f"WARN {w}")
    for f_ in fails:
        print(f"FAIL {f_}")
    print(f"\n{'不通过' if fails else '通过'}: {d.name}  (FAIL {len(fails)} / WARN {len(warns)})")
    print("提醒: 门5 的可执行冒烟按 domains.md 的域适配表另行执行")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
