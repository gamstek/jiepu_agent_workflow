# 甘草骨架特征碎片与洗脱规律（SKL 组）

## SKL-1 两大母核（论文 §3.2.3）

| 母核 | 类型 | [M+H]+ | [M−H]− | 特征碎片 |
|------|------|--------|--------|---------|
| Liquiritigenin | flavanone（甘草苷元） | 257.0814 | 255.0667 | **137.0233（+）、135.0088 / 119.0502（−）** |
| Isoliquiritigenin | chalcone（异甘草苷元） | 257.0814 | 255.0667 | 同上（同分异构） |

- 137.0233 = 对羟基苯甲酰基型碎片（A 环部分）；135.0088/119.0502 为其负离子对应
- 两母核 MS2 相同 → 靠保留行为（SKL-2）与 NMR（糖苷 anomeric 信号）区分

## SKL-2 糖苷洗脱三条规律（论文 §3.2.3，全文适用）

1. **Liquiritigenin 系（flavanone）先于 isoliquiritigenin 系（chalcone）**——同取代
   糖基时 flavanone 先出峰
2. **Liquiritigenin 糖苷**：7-O-Glc 先于 4'-O-Glc；同位置 Glc 先于 Api-Glc
   （论文验证对：neoliquiritin 系 vs liquiritin 系、apioside vs 无 Api）
3. **Isoliquiritigenin 糖苷（反规则）**：4-O-Glc 先于 4'-O-Glc；同位置
   Api-Glc 先于 Glc

**用法**：MS2 相同的糖苷异构体（化合物 15/16 = neo-liquiritin sulfite vs liquiritin
sulfite；17/18 = 对应 apioside；38/40/45/47 系列）按 tR 顺序对照规律定归属。

## SKL-3 糖基丢失质量（与 flavonoid-glycoside-msms 通用规则一致）

| 糖 | 丢失 Da | 例子 |
|----|--------|------|
| Glc（葡萄糖） | 162.05 | 417.1187 [M−H−Glc]⁻（化合物 7, m/z 661.1422） |
| Api（芹菜糖） | 132.04 | 549.1584 [M−H−Glc]⁻（化合物 14 → 再 −132 = 417.1185） |
| Glc+Api | 294.09 | 255.0655 [M−H−Api−Glc]⁻ |
| GluA（葡糖醛酸） | 176.03 | 见 SAP 组（皂苷） |
| H2SO3（亚硫酸酯） | 81.97 | 见 SF 组 |
| VP（4-乙烯基苯酚） | 120.06 | 135.0094 [M−H−H2SO3−Glc−VP]⁻ |

## SKL-4 骨架碎片核对清单（[derived] 归纳，数值原文）

解甘草黄酮谱时按顺序查：
1. 母核 137.0233 / 135.0088 / 119.0502 在否 → 判断是甘草黄酮骨架
2. 苷元 257.0814（+）/ 255.0667（−）在否 → 判断是否糖苷（丢失 Glc/Api 后回到苷元）
3. −H2SO3 丢失在否 → 亚硫酸盐加合物（SF-1）
4. 144.1015/84.0809/70.0648 在否 → 甘草碱（SF-2）
5. 351.0564/193.0348 或 497.1143/339.0927 → 皂苷（SAP）
6. 连续 −18/−120（HOD）→ C-苷黄酮（OTH-1）
7. −56/−68/−70（IB/IP/MBE）→ prenyl 黄酮（OTH-3）
