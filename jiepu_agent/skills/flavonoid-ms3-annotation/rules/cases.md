# 案例库（欧芹 36 峰全流程 + 蔬果调查）

> 来源：主文 §"Application to parsley"（欧芹分析）+ SI 表 S17（36 峰注释表）+
> 主文 §"Survey of aglycone diversity"（16 种蔬果）。案例价值：把 IH/MA/FP/OS/SC
> 五组规则串成一条完整注释流水线，并给出可复算的数值锚点。

## 案例一：欧芹 36 峰注释（S17 全表）

**流程**（逐峰）：MS2 剥糖（MA-1）→ MSMS-aglycone 定苷元（MA-2）→ 母离子−苷元
= 取代基增量（OS-1）→ 对候选苷元×取代基组合跑 Jaccard > 0.3（SC-1/2）→ 确认。

**结果**：36 峰全部注释，**16 个新黄酮**（新组合 8 + 新取代基 5 + 新苷元 2 +
其他 1）：
- **5 个苷元家族**（全部经标准品 MS2 比对确认）：apigenin 271.0601、
  kaempferol 287.0550、luteolin 287.0556、diosmetin 301.0712、isorhamnetin 317.0661
- **2 个未知苷元**：C16H13O7+（m/z 317.066，isorhamnetin 异构体候选）、
  C17H15O6+（m/z 315.050）——MS3 谱与 isorhamnetin 标准品不同 → 确认为
  新苷元（见 MA-2 等价性的应用：无标准品命中即新结构线索）
- **5 个新取代基**：C10H16O5、C17H22O7、C17H24O7、C9H12O2、C13H20O7
  （增量见 o-substituents.md OS-2 表）

## 可复算峰示例（与可执行件一致）

| 峰 | 实测 [M+H]+ | 苷元 | 取代基增量解析 |
|----|-------------|------|----------------|
| 峰4 | 565.1553 | apigenin 271.0601 | −Pentose 132.0423（Δ=294.0952 → 组合） |
| 峰5 | 433.1135 | apigenin 271.0601 | Δ=162.0528 → Hexose（单项） |
| 峰15 | 735.2127 | apigenin 271.0601 | Δ=464.1526 → Hex 162.0528 + Malonyl 86.0004 + C10H16O5 216.0998 [novel] |
| 峰19 | 697.1614 | kaempferol 287.0550 | Δ=410.1064 → Hex+Hex+Malonyl（或 Pentose+Rhamnosyl+Tartaryl 简并，MS2 裁决） |
| 峰26 | 771.20 系 | diosmetin/isorhamnetin 系 | C17H22O7 / C17H24O7 [novel] 相关 |

```bash
# 复算三个关键峰
python3 references/flavonoid_ms3.py ms3 433.1135 C15H11O5+   # 峰5：Hexose 命中
python3 references/flavonoid_ms3.py ms3 697.1614 C15H11O6+   # 峰19：组合候选含 Malonyl
python3 references/flavonoid_ms3.py ms3 735.2127 C15H11O5+   # 峰15：C10H16O5 [novel] 命中
```

## 案例二：16 种蔬果苷元多样性调查

- 采集对象：16 种市售蔬果（芹菜、欧芹、莴苣、菠菜、洋葱、青椒、西兰花、
  番茄、胡萝卜、萝卜、卷心菜、苹果、香蕉、柑橘、草莓、葡萄等，具体清单见主文）
- 结论：quercetin / isorhamnetin 型黄酮醇是蔬果中最普遍苷元；多种蔬果共享
  同一苷元库 → 注释时可跨样品复用已确认苷元
- 方法意义：半靶向流程（非全扫描搜库）使 16 种样品 × 36 峰规模的注释
  工作量可控，且能发现苷元级新结构

## 案例三：S2 碎片归属表（1,080 碎片，未转录）

Table S2（fragment_assignments.xls）含 1,080 条标准品碎片归属，是"这个碎片
在哪个化合物里怎么来的"的逐条实例库。本 skill 未转录该表（体积/版式风险），
**需要逐条证据时直接读 xls**——它是 FP-2 表的实证底座（读法：按类别×取代基
筛选行，比对公式与质量）。
