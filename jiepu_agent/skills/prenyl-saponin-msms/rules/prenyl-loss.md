# 异戊烯基（Prenyl）丢失规则

**来源**：SI §Results and Discussion: MS/MS behavior of phenolic compounds + Table 2（14/17/55）+ Figure 6S
**数据**：负离子模式，LCQ 离子阱（名义质量）+ IT-TOF HRMS（SI Table 1S）

## 规则 PL-1：prenyl 主丢失 -55（C₄H₇）/-69（C₅H₉）

- **内容**：异戊烯基（3-methylbut-2-enyl，C₅H₉）在负离子 MS/MS 中**易于消除**，
  产生 [M-H-55]⁻（C₄H₇）与 [M-H-69]⁻（C₅H₉）两种主丢失
- **实测锚点**（14，isoangustone A，[M-H]⁻ 421）：
  MS2 421 → 352（-69，C₅H₉，基峰）、366（-55，C₄H₇，同时出现）、309
  ——同一 prenyl 的两种断裂方式并存
- **可执行化**：`match_neutral_loss(55.0548, C4H7; 69.0704, C5H9)`；命中其一或两者 →
  prenyl 取代候选
- **来源**：SI §MS/MS behavior（"-55 Da and -69 Da"）+ Table 2

## 规则 PL-2：重排变体 -56（C₄H₈）/-68（C₅H₈）

- **内容**：因分子重排差异，prenyl 还产生 [M-H-56]⁻（C₄H₈）与 [M-H-68]⁻（C₅H₈）
  变体丢失（原文：due to discrepant rearrangement of different molecules）
- **实测锚点**：17（semilicoisoflavone B）MS2 出 295（-56）；55（licoisoflavone B）
  MS2 基峰 283（-68）
- **判定用法**：-55/-69 与 -56/-68 并存是**同一 prenyl 的正常行为**，不是两个取代基
  （见 SKILL.md 纪律 3）
- **可执行化**：`match_neutral_loss(56.0626, C4H8; 68.0626, C5H8)`
- **来源**：SI §MS/MS behavior

## 规则 PL-3：prenyl-羟基环化丢失 -86（C₅H₁₀O）

- **内容**：prenyl 与**邻位羟基环化**（成二氢吡ran环）后，中性丢失 **C₅H₁₀O（-86 Da）**
- **实测锚点**：17 与 55 都从 [M-H]⁻ 351 产生 m/z 265（-86，C₅H₁₀O）——两个
  isoflavone 异构体的共同特征
- **判定用法**：谱中 -86 与 -55/-69/-56/-68 并存 → prenyl 且**有邻位 OH**（环化能力）
- **可执行化**：`match_neutral_loss(86.0732, C5H10O)`
- **来源**：SI §MS/MS behavior（"neutral loss of C5H10O (-86 Da) was observed from the
  prenyl ring"）

## 规则 PL-4：isoflavone 骨架 40% 碰撞能下几乎不裂解

- **内容**：**isoflavone 骨架在 40% 碰撞能下几乎不产生骨架裂解碎片**——MS/MS 碎片
  全部来自取代基（prenyl、甲氧基）的丢失
- **实测锚点**：14/17/55 三个 isoflavone 的 MS2/MS3 均无 C 环裂解碎片
  （对比 flavanone/chalcone 的 C 环裂解，见 FC 规则）
- **判定用法**：黄酮类 [M-H]⁻ 谱中**只有取代基丢失、无骨架碎片** → isoflavone 骨架
  候选（阳性信号，而非"信息不足"）
- **来源**：SI §MS/MS behavior（"isoflavone backbones of 14, 17 and 55 could hardly
  cleave under a collision energy of 40%"）

## 规则 PL-5：多 prenyl 判据

- **内容**：多个 prenyl 时，每个 prenyl 独立产生丢失系列。14 有两个 prenyl：
  MS2 中 -55 与 -69 **同时以可观强度成对出现**
- **判定用法**：数 prenyl 个数 = 观察到的完整丢失系列组数（每组含 -55/-69 或
  -56/-68）；单 prenyl 时 -55 与 -69 也可能并存（PL-1 锚点 14 的两个 prenyl 本身就
  是 -55/-69 各一对）——需结合分子式（14 = C25H26O5 两个 prenyl）与丢失组合判断
- **来源**：SI §MS/MS behavior（"compound 14 have two prenyl groups. It could produce
  m/z 352 (-69) and m/z 366 (-55) simultaneously"）+ Table 1S

## 规则 PL-6：甲氧基 -15（CH₃·）先于 prenyl 裂解

- **内容**：同时带甲氧基与 prenyl 时（香豆素 30/13），**CH₃· 消除先于 prenyl 裂解**
- **实测锚点**：30（glycycoumarin，[M-H]⁻ 367）与 13（glycyrol，365）的 MS/MS 中
  prenyl 裂解排在 -15 之后；kumatakenin（a，313）双甲氧基连续两次 -15：
  313 → 298 → 283
- **判定用法**：谱序解释优先按"甲氧基先丢、prenyl 后丢"排布；-15 系列用于数甲氧基
  个数（-15×n）
- **来源**：SI §MS/MS behavior（"the cleavage of prenyl group were subsequent to the
  elimination of CH3· group"）+ 正文 §3.3（p43）

## 已知限制

- prenyl 断裂位置（C-2″–C-3″ vs C-1″–C-2″）在香豆素中可区分（CM-3），黄酮中
  未给断裂位置判据
- 本规则为负离子模式；正离子 prenyl 行为未覆盖（甘草 isoflavone 正离子规则见
  flavonoid-msms NI-5 体系的 isoflavonoid 部分）
