# IHD 启发式（IH 组）—— 先定类别，再想碎片

> 来源：主文（FlavonoidSearch 系统）§"Heuristics for improving annotation efficiency"
> + SI Methods（FlavonoidSearch-SI-Methods_Figs_TabS4-S15-S18.pdf）。这是整个流程的
> **第 0 步**：MSMS-aglycone 拿到苷元分子式后，先算 IHD 圈定候选类别，再查该类别
> 的期望碎片，避免对 100+ 类别盲目比对。

## IH-1 骨架 IHD 计算

对正离子骨架 CaHbOc+（[M+H]+ 扣掉全部 O-取代基、保留 C 型取代基后的离子），

**IHD = (2a + 2 − b) / 2**

- 只对**骨架离子**有意义：含 O-糖苷/酰基的母离子必须先剥糖再算
- 例：apigenin [M+H]+ C15H11O5+ → IHD = (2×15+2−11)/2 = 10.5 → flavone 类
- 可执行件：`python3 references/flavonoid_ms3.py ihd C15H11O5+`

## IH-2 IHD 分级表（类别候选集）

| IHD | 类别 |
|-----|------|
| 11.5 | Coumestan |
| 10.5 | Flavone, Flavonol, Anthocyanidin, Isoflavone（+ Aurone, 4-Phenylcoumarin，仅有 IHD 无 S6 预测行） |
| 9.5 | Chalcone, 2'-OH Chalcone, Flavanone, Dihydroflavonol, Isoflavanone, Pterocarpan |
| 8.5 | Flavan-3-ol, Isoflavan, Dihydrochalcone |

苷元 IHD 落档后，候选类别集 = 该档全部类别（10.5 档 4 个主类 + 2 个无规则类，
9.5 档 6 个，8.5 档 3 个）。

## IH-3 四条碎裂启发式（SI Methods）

1. **同档类别碎裂趋势相似**：相同 IHD 的类别，C 环裂解与小中性丢失的相对强度
   大体一致（2'-OH 查尔酮像黄烷酮即此规律，见 msms-category.md）
2. **低 IHD → C 环裂解为主；高 IHD → 小中性丢失 + A/B 环取代基丢失为主**：
   - 8.5 档（Flavan-3-ol/Isoflavan/Dihydrochalcone）：C 环裂解 ++，小丢失 −
   - 9.5 档：C 环裂解 ++，小丢失 +/++
   - 10.5/11.5 档：小丢失 ++（Coumestan 只见 CO/CO2/C2O2/C2O3），C 环裂解弱或缺失
3. **A/B 环取代基丢失强度依赖取代基来源位置**：同一丢失量，A 环侧与 B 环侧的
   倾向不同（S6 的 -A/-B 后缀即表达此差异）
4. **C 环裂解与小中性丢失不受 A/B 环甲氧基影响**；各取代基独立丢失 + 组合丢失
   （如 OH+Prenyl 行同时给出两种单丢与组合期望）

## IH-4 表 S4 强度矩阵（SI，15 类 × 取代基组合）

表 S4 给出每类别在 OH / OH,OMe / OH,OMe,Prenyl / OH,OMe,Pyran 等取代基组合下
C 环裂解、小丢失、取代基丢失的三列强度（+ / ++ / −）。趋势要点：

| 类别 | C 环裂解 | 小丢失 | 取代基丢失 |
|------|---------|--------|-----------|
| Coumestan | − | ++（CO/CO2/C2O2/C2O3） | + |
| Anthocyanidin | + | ++（CO/C4H2O3） | + |
| Flavonol | ++（1,3A+ 121.029） | ++（H2O/CH2O2/C2O2） | + |
| Flavanone | ++ | + | + |
| Dihydroflavonol | + | ++ | + |
| Isoflavanone | ++ | ++ | + |
| Flavan-3-ol | ++ | − | + |
| Dihydrochalcone | ++ | − | + |
| Pterocarpan | + | + | ++（OMe/Prenyl 时） |

**用法**：表 S4 回答"该类别+该取代基组合大致怎么碎"（强度矩阵）；表 S6 回答
"具体期望哪些碎片、多精确"（逐项规则）。强度矩阵受取代基组合影响，逐项规则
按 S6 查。

## 可执行件验证（自检覆盖）

- ihd(C15H11O2+) = 10.5（flavone）、ihd(C15H13O2+) = 9.5（flavanone）、
  ihd(C15H9O4+) = 11.5（coumestan）、ihd(C15H15O3+) = 8.5（flavan-3-ol）、
  ihd(C15H15O2+) = 8.5（dihydrochalcone）——与论文分级表逐一对上
- 欧芹未知苷元 C16H13O7+ → IHD 10.5 → 属 10.5 档（论文定位为 isorhamnetin 异构体）
