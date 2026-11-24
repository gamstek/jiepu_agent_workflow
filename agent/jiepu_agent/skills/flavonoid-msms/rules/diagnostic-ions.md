# 三个关键诊断离子（A 环取代模式判定）

**来源**：§2.1（p3-5）、Table 2（p4）、Table 3（p5）、Table A4-A9（p21-23）
**模式**：正离子 CID-MS/MS（[M+H]+），30 种黄酮中系统验证

## 规则 DI-1：m/z 153 —— A 环双羟基 + C 环 C-4 酮（flavone/flavonol 类）

- **产物离子**：m/z 153.0182（C7H5O4+，精确质量，误差 0.7-2.6 ppm）
- **结构指示**：A 环 C-6 和 C-8 各一个 OH（两个 OH），C 环 C-4 有 C=O（酮氧）
- **裂解归属**：C 环 C1-C4 间裂解，保留 A 环 → 记作 rC1,4^A；对应中性丢失 = PI − 153
- **适用条件**：正离子模式；flavone/flavonol/flavanone/flavanolol/isoflavone 均可产生；
  有 C=O 酮氧是前提（见 DI-3 对照）
- **观察到的化合物**（Table 2）：Quercetin、Morin、Isorhamnetin、Kaempferide、Kaempferol、
  Galangin（flavonol）；Apigenin、Luteolin、Chrysin（flavone）；Aromadedrin（flavanolol）；
  Eriodictyol、Naringenin（flavanone）；Genistein（isoflavone）
- **判定用法**：谱中出现 153 → A 环 C-6/C-8 双羟基，且化合物为黄酮（非黄烷醇）

## 规则 DI-2：m/z 167 —— A 环 1 OH + 1 OMe + C 环 C-4 酮

- **产物离子**：m/z 167.0339（C8H7O4+，精确质量，误差 2.4 ppm）
- **结构指示**：A 环 C-6 有 OH、C-8 有 OCH3，C 环 C-4 有 C=O；与 153 的差 = 一个甲氧基（+14）
- **裂解归属**：rC1,4^A（与 153 同裂解位）
- **适用条件**：正离子模式；A 环带甲氧基的黄酮
- **观察到的化合物**（Table 2）：Rhamnetin（flavonol）、Sakuranetin（flavanone）、
  Genkwanin（flavone）；Isorhamnetin/Kaempferide 亦产（Table A5/A8 精确质量确认 317 rC1,4^A→153 处为 153，167 由其 153 同源裂解产生？见下注）
- **判定用法**：谱中出现 167 → A 环 C-6 OH + C-8 OMe 组合，判定甲氧基在 **A 环**（区别于 B 环甲氧基——B 环甲氧基黄酮如 isorhamnetin 不产 167）

> **注意（Table 2 读数）**：Table 2 列 m/z 167 的化合物为 Rhamnetin、Sakuranetin、Genkwanin；
> Isorhamnetin 的甲氧基在 B 环 C-3'，正离子谱中 **不产生 167**（其诊断离子为 153；
> A 环裂解另给出 m/z 139 = 317 rC4,10^A）。这是"甲氧基位置 → 诊断离子"判定的关键反例。

## 规则 DI-3：m/z 151 —— 黄烷醇（无 C-4 酮）A 环双羟基

- **产物离子**：m/z 151.0390（C8H7O3+，精确质量，误差 2.0 ppm）
- **结构指示**：A 环 C-6/C-8 两个 OH，**C 环 C-4 无酮氧**（未氧化的 CH2）——黄烷醇 flavanol 类专属
- **裂解归属**：C 环 C3-C10 间裂解 → rC3,10^A
- **适用条件**：正离子模式；flavanol（catechin 类）；有酮氧的黄酮（flavone/flavonol）不产 151
- **观察到的化合物**（Table 2）：Catechin、Epicatechin、Gallocatechin、Epigallocatechin（flavanol）

## 规则 DI-4：诊断离子 → 亚类反推（组合判据）

| 诊断离子组合 | 判定 |
|-------------|------|
| 153 有 + 151 无 | flavone / flavonol / flavanone / isoflavone（C-4 有酮） |
| 151 有（±153 无） | flavanol（C-4 无酮） |
| 167 有 | A 环 C-8 甲氧基（flavone/flavanone/flavonol 视其他证据） |
| 153 有 + 167 无 + 含 OMe | 甲氧基在 B 环（如 isorhamnetin） |

**应用示例（Table 3，p5）**：Quercetin → m/z 153（A 环 2 OH）；
Sakuranetin → m/z 167（A 环 1 OH + 1 OMe）；Epigallocatechin → m/z 151（黄烷醇无酮）。
产物离子颜色标注对应 PI 的相同结构片段，即碎片保留 A 环结构。

## 精确质量速查（Tables A4-A9 汇总）

| 诊断离子 | 实测 m/z | 理论 m/z | 分子式 | 源化合物例证 |
|---------|---------|---------|--------|------------|
| 153 | 153.0183-153.0186 | 153.0182 | C7H5O4+ | chrysin 255 rC1,4^A（0.7 ppm）、isorhamnetin（2.6）、kaempferol（1.3） |
| 167 | 167.0343 | 167.0339 | C8H7O4+ | rhamnetin 317 rC1,4^A（2.4） |
| 151 | 151.0393 | 151.0390 | C8H7O3+ | rhamnetin 179−CO（2.0） |
