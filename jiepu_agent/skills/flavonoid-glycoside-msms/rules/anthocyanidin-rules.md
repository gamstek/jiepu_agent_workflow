# 花青素（Anthocyanidins/Anthocyanins）MS/MS 专属规则

**来源**：§3.1.1（p8-9）、Table 2/3（p10-11）
**⚠ 本库 m/z 为名义质量；精确质量核对走 calc_* 工具**

## 规则 AC-1：前体离子是 [M]+ 而非 [M+H]+

- **内容**：anthocyanidins/anthocyanins 的 C 环氧原子**天然带正电荷**（flavylium 结构），
  MS/MS 以 **[M]+** 为前体离子——这是与所有其他黄酮亚类的第一判别特征
- **判定用法**：前体 m/z = 整数分子量（无 +H/+Na 位移）且谱图正离子模式 →
  优先考虑花青素类
- **来源**：p8

## 规则 AC-2：0,3A+ 专属离子（m/z 121）

- **内容**：0,3A+ 仅花青素类产生，归因 **C1-C2 双键**（C 环氧正电荷的电子结构来源）；
  cyanidin、pelargonidin、malvidin、delphinidin 均出 m/z 121
- **判定用法**：正离子谱出 121 + 前体为 [M]+ → anthocyanidin
- **来源**：p9；Table 3（cyanidin m/z 121）

## 规则 AC-3：无 1,3A+；但出 0,2A+ 与 0,2B+

- **内容**：花青素**不产生 1,3A+**（Table 2 矩阵中 1,3A+ 为 ×），但产生：
  - 0,2A+：cyanidin m/z 149
  - 0,2B+：cyanidin m/z 137（注意：**无 C2=C3 双键仍出 0,2B+**——花青素是
    RC-3"需 C2=C3"规则的唯一例外，归因 C1-C2 双键）
- **同 m/z 陷阱**：m/z 121 在 kaempferol（flavonol）是 0,2B+，在 cyanidin 是 0,3A+——
  用前体离子类型（[M+H]+ vs [M]+）区分
- **来源**：p9，Table 2/3

## 规则 AC-4：Table 2/3 花青素行速查

| 项 | 值 |
|----|-----|
| 代表化合物 | cyanidin（PI m/z 287 [M]+） |
| 环特征 | C1-C2 与 C3-C4 双键；C3-OH ✓；C2=C3 ×；C4 酮 × |
| 中性丢失 | H2O, CO |
| 碎片 | 0,2A+ 149；0,3A+ 121；0,2B+ 137 |
| 不产生 | 1,3A+、0,4B+、1,4B+、B 环裂解 |

- **来源**：Table 2/3（p10-11）

## 已知限制

- 花青素糖苷（anthocyanin 3-葡糖苷等）在 LIPID MAPS 中约 240 个，但本综述
  未给出其糖苷专属 m/z 表；糖部分碎裂参照 GF-2~GF-6 通则
- 本库仅含 4 种花青苷元示例（cyanidin/pelargonidin/malvidin/delphinidin），
  其他花青素（如 peonidin、petunidin）未给数据，属外推
