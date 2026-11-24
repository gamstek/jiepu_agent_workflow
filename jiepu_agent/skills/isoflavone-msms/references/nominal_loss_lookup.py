#!/usr/bin/env python3
"""大豆异黄酮名义质量丢失计算器（isoflavone-msms skill，离子阱低分辨语境）。

数据来源: 方高等《淡豆豉异黄酮苷及其苷元的电喷雾离子阱质谱分析》
(第二军医大学学报 2013, 34(10): 1108-1115)，CID 35V，名义质量。

用法:
    python3 nominal_loss_lookup.py 255      # 列出 255 的可能丢失来源
    python3 nominal_loss_lookup.py 417 -c   # 按裂解树展开（级联丢失）
    python3 nominal_loss_lookup.py --tree   # 打印 3 对化合物完整裂解树

注意: 低分辨名义质量只能给"可能组合"，不承诺唯一解（rules/pitfalls.md PT-1/PT-3）。
"""
import sys

# 名义质量丢失表（rules/rules.md LR-4）
LOSSES = {
    "Glu (-C6H10O5)": 162,
    "Glu+HCOOH": 208,
    "HCOOH": 46,
    "CO": 28,
    "2CO": 56,
    "CO2": 44,
    "CH3": 15,
    "H2O": 18,
    "H": 1,
}
# 各极性可用的丢失（正离子无加合通道丢失；负离子无 -H2O/-RDA 记录）
LOSSES_BY_MODE = {
    "+": {k: v for k, v in LOSSES.items() if k not in ("Glu+HCOOH", "HCOOH")},
    "-": LOSSES,
}

# 3 对化合物裂解树（rules/fragmentation.md FR-1/2/3）
TREES = {
    "daidzin/daidzein": {
        "+": {417: ("[M+H]+", {255: ("-Glu -> [M+H]+ aglycone", {227: ("-CO", {}), 199: ("-2CO", {}), 137: ("RDA", {})})})},
        "-": {461: ("[M+HCOO]-", {253: ("-Glu-HCOOH -> [M-H]- aglycone", {225: ("-CO (100%)", {}), 209: ("-CO2", {})}), 415: ("-HCOOH -> [M-H]-", {})})},
    },
    "glycitin/glycitein": {
        "+": {447: ("[M+H]+", {285: ("-Glu -> [M+H]+ aglycone", {229: ("-2CO", {}), 270: ("-CH3 (OCH3)", {})})})},
        "-": {491: ("[M+HCOO]-", {283: ("-Glu-HCOOH -> [M-H]- aglycone", {268: ("-CH3 (OCH3)", {})}), 445: ("-HCOOH -> [M-H]-", {})})},
    },
    "genistin/genistein": {
        "+": {433: ("[M+H]+", {271: ("-Glu -> [M+H]+ aglycone", {243: ("-CO", {}), 215: ("-2CO", {}), 253: ("-H2O (5-OH)", {}), 153: ("RDA", {})})})},
        "-": {477: ("[M+HCOO]-", {269: ("-Glu-HCOOH -> [M-H]- aglycone", {268: ("-H", {}), 225: ("-CO2 (100%)", {})}), 431: ("-HCOOH -> [M-H]-", {})})},
    },
}


def explain(mz: int) -> None:
    """给定产物 m/z，列出可能是哪些前体丢了什么。"""
    print(f"m/z {mz} 的可能来源（名义质量）:")
    found = False
    for name, comp in TREES.items():
        for mode, tree in comp.items():
            allowed = set(LOSSES_BY_MODE[mode].values())
            for parent, (plabel, children) in tree.items():
                if parent == mz:
                    print(f"  [{name} {mode}] 是前体离子: {parent} {plabel}")
                    found = True
                delta = parent - mz
                if delta in allowed and delta > 0:
                    print(f"  [{name} {mode}] {parent} {plabel} -> {mz}  ({_loss_name(delta)})")
                    found = True
                for child, (clabel, grandchildren) in children.items():
                    if child == mz:
                        print(f"  [{name} {mode}] MS2: {parent} -> {child} ({clabel})")
                        found = True
                    for gchild, (glabel, _) in grandchildren.items():
                        if gchild == mz:
                            print(f"  [{name} {mode}] MS3(苷元MS2): {child} -> {gchild} ({glabel})")
                            found = True
    if not found:
        print(f"  表中无直接记录；按丢失表候选: " +
              ", ".join(f"{mz + v} -{k.split()[0]}" for k, v in sorted(LOSSES.items(), key=lambda x: x[1])))
    print(f"\n丢失表: " + ", ".join(f"{k}={v}" for k, v in LOSSES.items()))


def _loss_name(delta: int) -> str:
    names = [k for k, v in LOSSES.items() if v == delta]
    return names[0] if names else f"未知丢失 {delta}"


def cascade(mz: int) -> None:
    """沿裂解树展开给定 m/z 的后续碎片。"""
    print(f"m/z {mz} 的后续裂解:")
    for name, comp in TREES.items():
        for mode, tree in comp.items():
            for parent, (plabel, children) in tree.items():
                if parent == mz:
                    print(f"  [{name} {mode}] {plabel}")
                    for child, (clabel, grandchildren) in children.items():
                        print(f"    MS2: {parent} -> {child} ({clabel})")
                        if grandchildren:
                            for gchild, (glabel, _) in grandchildren.items():
                                print(f"      MS3: {child} -> {gchild} ({glabel})")
                for child, (clabel, grandchildren) in children.items():
                    if child == mz:
                        print(f"  [{name} {mode}] MS2 产物: {parent} -> {child} ({clabel})")
                        if grandchildren:
                            for gchild, (glabel, _) in grandchildren.items():
                                print(f"    MS3: {child} -> {gchild} ({glabel})")


def show_tree() -> None:
    for name, comp in TREES.items():
        print(f"== {name} ==")
        for mode, tree in comp.items():
            print(f"  [{mode}]")
            for parent, (plabel, children) in tree.items():
                print(f"    {parent} {plabel}")
                for child, (clabel, grandchildren) in children.items():
                    print(f"      MS2 -> {child} {clabel}")
                    if grandchildren:
                        for gchild, (glabel, _) in grandchildren.items():
                            print(f"        MS3 -> {gchild} {glabel}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "--tree":
        show_tree()
    elif sys.argv[1] == "-c" and len(sys.argv) > 2:
        cascade(int(sys.argv[2]))
    else:
        explain(int(sys.argv[1]))
