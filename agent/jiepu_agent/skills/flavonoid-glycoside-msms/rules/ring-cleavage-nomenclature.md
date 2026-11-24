# 环裂解离子命名体系与亚类出现矩阵

**来源**：§3.1.1（p8-11）、Table 2（p10-11）、Table 3（p11）、Figure 7-9
**模式**：正离子 [M+H]+（花青素除外，见 anthocyanidin-rules.md）
**⚠ 本库 m/z 为名义质量（整数），非 HRAM 精确质量**

## 命名体系（Domon 式环裂解标记）

碎片离子标记 = (断键位置¹,²)(保留环)(电荷)。如 1,3A+ = C 环 1,3 键断、保留 A 环的正离子。

| 离子 | 断键 | 保留环 |
|------|------|--------|
| 1,3A+ | C 环 1,3 | A 环 |
| 0,2A+ | C 环 0,2 | A 环 |
| 0,3A+ | C 环 0,3 | A 环 |
| 0,2B+ / 1,3B+ / 0,4B+ / 1,2B+ / 1,4B+ | C 环对应键 | B 环 |
| B 环裂解 | C 环两侧 | A+C（不带 B） |

## 规则 RC-1：1,3A+ —— 所有亚类通用（花青素除外）

- **内容**：1,3A+ 在所有黄酮亚类 MS/MS 谱中普遍出现（anthocyanidins 除外），
  用于判定 **A 环取代基**（数量与种类）
- **适用**：正离子 [M+H]+；flavonols/flavanonols/flavanones/flavones/isoflavonoids 均产生
- **反例**：anthocyanidins 不产生 1,3A+（其 C1-C2 双键改变裂解路径）
- **来源**：p8-9，Table 2/3；交叉对照：flavonoid-msms 的 m/z 153（rC1,4^A）

## 规则 RC-2：0,2A+ —— 诊断 flavanonols 与 flavonols（C3-OH + C4 酮）

- **内容**：0,2A+ 出现 ⟺ C 环 C-3 有 OH 且 C-4 有酮。0,2A+ 是 flavanonols 与 flavonols 专属诊断
- **适用**：正离子；例：quercetin（flavonol）与 taxifolin（flavanonol）均出 m/z 165
- **反例**：flavanones（C3 无 OH）、flavones、flavanols 不出 0,2A+（Table 2 矩阵）
- **机制**（原文提议）：[M+H]+ 下 B 环以中性碎片形式脱离（quercetin 为卡宾样碎片、
  taxifolin 为取代苄醇），该模式亦反映 A 环取代基
- **来源**：p9，Figure 8

## 规则 RC-3：0,2B+ 与 1,3B+ —— 需 C2=C3 双键（flavones/flavonols）

- **内容**：0,2B+ 与 1,3B+ 仅当 C2=C3 双键存在时出现
- **适用**：flavones/flavonols；例：luteolin 出 0,2B+ m/z 137、1,3B+ m/z 133；
  kaempferol 出 0,2B+ m/z 121、1,3B+ m/z 135
- **例外**：anthocyanidins 无 C2=C3 双键也出 0,2B+（cyanidin m/z 137，归因 C1-C2 双键）
- **来源**：p9，Figure 9a

## 规则 RC-4：1,4B+ —— 需无 C2=C3 双键（flavanols/flavanonols/flavanones）

- **内容**：1,4B+ 在 C2-C3 双键缺失时出现
- **适用**：flavanols/flavanonols/flavanones；例：catechin（flavanol）与
  dihydrokaempferol（flavanonol）均出 m/z 165——**同 m/z 但结构不同**，须结合亚类区分；
  eriodictyol（flavanone）出 m/z 163
- **注意**：m/z 165 是"1,4B+（catechin 型）"与"0,2A+（quercetin/taxifolin 型）"的
  同值不同构陷阱——先定亚类再赋结构
- **来源**：p9，Figure 9b

## 规则 RC-5：0,4B+ —— 仅 flavanones

- **内容**：0,4B+ 仅 flavanones 产生，且伴随 H2O 中性丢失
- **适用**：正离子；例：naringenin 出 m/z 147
- **反例**：其他亚类未观察到 0,4B+（Table 2）
- **来源**：p9

## 规则 RC-6：0,3A+ —— 仅 anthocyanidins（C1-C2 双键）

- **内容**：0,3A+ 仅花青素类产生，归因 C 环 C1-C2 双键（C 环氧正电荷的来源）
- **适用**：cyanidin、pelargonidin、malvidin、delphinidin 均出 m/z 121
- **来源**：p9；详见 anthocyanidin-rules.md

## 规则 RC-7：B 环裂解 —— 无 C2=C3 + C4 酮（flavanonols/flavanones）

- **内容**：B 环整体裂解为中性碎片仅当：无 C2=C3 双键 且 C-4 有酮
- **适用**：flavanonols/flavanones；例：naringenin、eriodictyol、taxifolin 出 m/z 179/195
- **来源**：p10，Figure 9c

## 规则 RC-8：Table 2 亚类完整矩阵（Ring C 特征 × 离子出现）

**骨架级总表**——判定流程入口：先读矩阵确定该亚类"可能出哪些离子"，
再用 Table 3（subclass-diagnostic-ions.md）查具体 m/z。

| 亚类 | C2=C3 | C4 酮 | C3-OH | 中性丢失 | 1,3A+ | 0,2A+ | 0,3A+ | 0,2B+ | 0,4B+ | 1,2B+ | 1,3B+ | 1,4B+ | B 环裂解 |
|------|-------|-------|-------|---------|-------|-------|-------|-------|-------|-------|-------|-------|---------|
| Flavanols | × | × | ✓ | — | ✓ | × | × | × | × | ✓ | × | ✓ | × |
| Flavanonols | × | ✓ | ✓ | H2O, CO | ✓ | ✓ | × | × | × | × | × | ✓ | ✓ |
| Flavanones | × | ✓ | × | H2O | ✓ | × | × | × | ✓ | × | × | ✓ | ✓ |
| Flavones | ✓ | ✓ | × | H2O, CO | ✓ | × | × | ✓ | × | × | ✓ | × | × |
| Flavonols | ✓ | ✓ | ✓ | H2O, CO | ✓ | ✓ | × | ✓ | × | × | ✓/× | × | × |
| Anthocyanidins | × | × | ✓ | H2O, CO | × | ✓ | ✓ | ✓ | × | × | × | × | × |

> 注：Anthocyanidins 有 C1-C2 与 C3-C4 双键（不同于表中 C2=C3 列）；
> 1,2B+ 在 Table 2 中所有亚类均为 ×（未观测）。
> 来源：Table 2（p10-11）

## 判定用法

谱中出现碎片 → 查 RC-1~7 的专属离子表 → 能对上哪个离子 → 亚类候选 +
结构含义；多个亚类共享同 m/z 时（如 165）用矩阵的其他离子组合区分（见 SD-2 流程）。
