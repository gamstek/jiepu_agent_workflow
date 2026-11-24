# Ch4.9-4.11 + Ch5 规律（页 289-370）

> 来源：Niessen & Correa C., *Interpretation of MS-MS Mass Spectra of Drugs and Pesticides* (2017)，第 4.9-4.11 节（页 289-349）与第 5 章（页 351-370）。
> 所有 m/z 均为书中原文值。m/z 为标称值（低分辨）或书中给出的精确值（标注 4 位小数者）。同位素特征：Cl 的 35Cl/37Cl 丰度比 ≈ 3:1（书中称 2:1 峰对特征，35Cl 与 37Cl 峰差 2 Da）；Br 的 79Br/81Br ≈ 1:1（M+2 相对 M 约 100%）；S 使 M+2 峰增高约 4%。

---

## 4.9 抗真菌/抗霉菌化合物（页 289-296）

### 4.9.1 咪唑基抗真菌药（Imidazolyl Antimycotics，页 289-290）

#### 骨架特征
- 唑类（azoles）：含咪唑基（—C3H3N2）或三唑基（—C2H2N3）结构片段的唑类抗真菌药；作用靶点 CYP51 14α-脱甲基酶。
- 氯苄基取代（单氯苄基 / 二氯苄基）是该类最稳定的诊断结构单元，产生取代的�, tropylium 离子。
- 例外：O-苄基肟型（oxiconazole，[M+H]+ m/z 428）和苄基乙二醇缩酮型（ketoconazole，[M+H]+ m/z 531）**不产生** m/z 69 或 68 Da 丢失（见下），代之以 1-甲基咪唑分子离子 m/z 82（[C4H6N2]+•）。

#### 特征碎片离子
| m/z | 组成 | 指征 | 备注 |
|---|---|---|---|
| 69 | [C3H4N2+H]+ | 质子化咪唑 | 类特征离子 |
| 125 | [ClC6H4CH2]+ | 单氯苄基阳离子（取代 tropylium） | 单氯苄基化合物 |
| 159 | [Cl2C6H3CH2]+ | 二氯苄基阳离子 | 二氯苄基化合物 |
| 131 | [C5H4ClS]+ | (2-氯噻吩-3-基)甲基阳离子 | tioconazole |
| 199 | [C6H5S—C6H4CH2]+ | 4-(苯硫基)苄基阳离子 | fenticonazole |
| 181 | [C9H6ClS]+ | (7-氯-1-苯并噻吩-3-基)甲基阳离子 | sertaconazole |
| 193 | 1-(4-氯苄基)咪唑+H+ | 骨架重排：醚烷基（苄基）迁移至咪唑环 | econazole |
| 199 | 1-[(2-氯噻吩-3-基)甲基]咪唑+H+ | 同上重排 | tioconazole |
| 227 | 1-(2,6-二氯苄基)咪唑+H+ | 同上重排 | isoconazole / miconazole（2,4-异构体） |
| 82 | [C4H6N2]+• | 1-甲基咪唑分子离子 | oxiconazole/ketoconazole（替代 m/z 69） |
| 81 | [C4H4N2]+ | 1-(亚甲基)咪唑-1-鎓 | enilconazole (Q-TOF) |
| 109 | [C6H9N2]+ | 1-(丙-2-烯-1-基)-1H-咪唑+H+（烯丙基迁移至咪唑 N） | enilconazole (Q-TOF) |
| 201 | [C9H7Cl2O]+ | 2,4-二氯苯乙烯基-α-基(亚甲基)氧鎓 | enilconazole (Q-TOF)，等效丢失 2-乙基-1H-咪唑 C5H8N2（−96 Da） |

#### 特征中性丢失
| 质量差 | 组成 | 指征 |
|---|---|---|
| 68 Da | C3H4N2（咪唑） | 含咪唑基唑类；enilconazole MS3：255→187 |
| 69 Da | C2H3N3（1H-1,2,4-三唑） | 三唑类（见 4.9.2） |
| 42 Da | CH3CH=CH2（丙烯） | enilconazole MS2：297→255（丙基链） |
| 28 Da | CO | enilconazole MS4：187→159（伴重排为 2,4-二氯苄基阳离子） |
| 80 Da | C5H8N2（2-乙基-1H-咪唑） | enilconazole Q-TOF：297→201 |

#### 判定规则
- [M+H]+ 中含 m/z 69 与/或 68 Da（C3H4N2）丢失 → 咪唑基唑类。
- 出现 m/z 125（单氯苄基）或 159（二氯苄基）→ 氯代苄基取代唑类；m/z 109 指示氟苄基、m/z 251 指示 2-氯-4-(4-氯苯氧基)苄基。
- 出现 m/z 193/199/227（苄基迁移重排产物）→ 咪唑类 + 醚键 + 氯苄基骨架（econazole 型）。
- 无 m/z 69/68 Da 丢失而是 m/z 82 → 肟醚或缩酮型（oxiconazole/ketoconazole 型）。

### 4.9.2 三唑基抗真菌药（Triazolyl Antifungals，页 290-292）

#### 骨架特征
- 三唑基（1H-1,2,4-三唑，C2H3N3）取代；20 个化合物研究。氯苄基规则同 4.9.1：单氯苄基 → m/z 125；二氯苄基 → m/z 159。

#### 特征碎片离子
| m/z | 组成 | 指征 | 备注 |
|---|---|---|---|
| 70 | [C2H4N3]+ | 质子化三唑 | 类特征离子 |
| 125 | [ClC6H4CH2]+ | 单氯苄基阳离子 | cyproconazole(292)/fenbuconazole(337)/metconazole(320)/myclobutanil(289)/terbuconazole(308) |
| 159 | [Cl2C6H3CH2]+ | 二氯苄基阳离子 | bromuconazole(376)/dichlobutazole(328)/diniconazole(326)/etaconazole(328)/hexaconazole(314)/penconazole(284)/propiconazole(342) |
| 109 | [FC6H4CH2]+ | 2-/4-氟苄基阳离子 | flutriafol (302) |
| 251 | [ClC6H4O—ClC6H3CH2]+ | 2-氯-4-(4-氯苯氧基)苄基阳离子 | difenoconazole (406) |
| 194 | 1-(4-氯苄基)-2H-1,2,4-三唑+H+ | 4-氯苄基迁移至三唑环的重排 | fenbuconazole |
| 225 | [M+H−69]+ | 丢失 1H-三唑 | triadimefon (294) |
| 197 | — | 225 再丢 CO（叔丁基重排至羰基 α-C） | triadimefon |
| 69 | [C5H9]+（3-甲基丁-1-烯-3-基碳正离子） | 197 再丢 4-氯苯酚；或 propiconazole 的 4-丙基-1,3-二氧戊环裂解 | triadimefon/propiconazole |
| 57 | [C4H9]+ | 叔丁基碳正离子 | triadimefon |

#### 判定规则
- 三唑类特征：m/z 70 与/或 69 Da（C2H3N3）丢失；氯苄基阳离子 m/z 125/159。
- 若 m/z 69 丰度大于 m/z 70 且无氯苄基 → 提示丙基二氧戊环（propiconazole 型）。
- 判定前必须核对准确质量区分 [C2H4N3]+（70.040）与烃类离子（如 [C5H9]+ 69.070）。

### 4.9.3 苯并咪唑类杀菌剂（Benzamidazole Fungicides，页 292-293）

#### 骨架特征
- 苯并咪唑环 + N-氨甲酸甲酯基（carbendazim 型）或杂环取代。农业用果实保鲜剂，正离子模式。

#### 特征碎片离子与丢失（以 carbendazim [M+H]+ m/z 192 为基准系列）
| m/z | 丢失 | 组成/指征 |
|---|---|---|
| 160 | −CH3OH（32 Da） | carbendazim 系列 |
| 132 | −CO（28 Da） | 续 160 |
| 105 | −HCN（27 Da） | 续 132 |
| 192 | −C4H9NCO（丁基异氰酸酯，99 Da） | benomyl (291) → 与 carbendazim 结构相同，随后同上 160/132/105 |
| 175 / 131 | −HCN / −CS | thiabendazole (202) |
| 65 | [C5H5]+ 环戊二烯基阳离子 | thiabendazole 次要 |
| 92 | [H2N—C6H4]+ 2-氨基苯基阳离子 | thiabendazole 次要 |
| 172 | −CH3C≡N（乙腈，41 Da） | rabendazole (213) |
| 145 | 续 −HCN | rabendazole |
| 118 | [C7H6N2]+• 苯并咪唑分子离子 | rabendazole |

#### 判定规则
- 苯并咪唑-N-氨甲酸甲酯类：‑CH3OH → −CO → −HCN 的 32/28/27 Da 连续丢失级联（160→132→105）是确定判据。
- benomyl 先丢 99 Da（C4H9NCO）落到 carbendazim 骨架 → 同一级联 → 可判 benomyl。

### 4.9.4 其他类杀菌剂（页 293-295）

#### 烯丙胺类（naftifine 288 / terbinafine 292）
- 甲基胺基两侧 C—N 键直接断裂（不能 H 重排），成对互补离子：
  - naftifine: m/z 170 [C12H11N+H]+、117 [C9H9]+、141 [C11H9]+（1-萘基甲基阳离子）
  - terbinafine: m/z 141、150 [C10H15N+H]+、170、121 [C9H13]+

#### 硫代/尿素类
| 化合物 | [M+H]+ | 特征丢失（m/z 结果） |
|---|---|---|
| thiophanate-methyl | 343 | −CH3OH→311；−HN=C=O→268；−CH3OCON=C=S（甲氧羰基异硫氰酸酯）→226；226 −CH3OH→194；226 −HNCO→151 [H2N—C6H4—N=C=S+H]+ |
| bupirimate | 317 | −(CH3)2NH→272；−SO3（二甲氨基重排）→237；−(CH3N=CH2 + SO2)→210（= 质子化 ethirimol） |
| ethirimol | 210 | −NH3→193；−C2H4→182→−CH3•→167；−C2H5NH2→165；−C3H7OH→150；140 [C8H14NO]+（断嘧啶环） |

#### 呋喃苯胺类（furanilides）
| m/z | 组成 | 指征 |
|---|---|---|
| 137 | [C7H9O—C=O]+ | (2,3,5-三甲基呋喃-3-基)酰基阳离子，methfuroxam (230) |
| 95 | [C4H3O—C=O]+ | 呋喃-2-基酰基阳离子，furalaxyl (302) |
| 109 | [C5H5O—C=O]+ | (2-甲基呋喃-3-基)酰基阳离子，fenfuram (202) |
| 120 | [C6H5—N=C=O+H]+ | 质子化异氰酸苯酯（丢呋喃环），methfuroxam/fenfuram |

- furalaxyl：−CH3OH→270，−CO→242（N-甲基丙酸酯取代基）。

#### Quinomethionate（235）
- −CO→207；−S=C=O（硫代羰基硫）→175；−CO、−CS→163。

#### Tolnaftate (308)/tolciclate (324)（硫代→硫醇重排实例，与 4.11.4 同机理）
| m/z | 组成 | 指征 |
|---|---|---|
| 180 | N-(羟基硫代甲酰基)-N-(3-甲基苯基)甲亚胺鎓 | 丢萘（tolnaftate）或苯并降冰片烷 C11H12（tolciclate） |
| 164 | N-硫代甲酰基-N-(3-甲基苯基)甲亚胺鎓 | thiono–thiolo 重排产物 |
| 148 | N-甲酰基-N-(3-甲基苯基)甲亚胺鎓 | thiono–thiolo 重排产物 |

#### 负离子模式（页 295，表外数据）
| 化合物 | [M−H]− | 特征离子/丢失 |
|---|---|---|
| Clodantoin | 345 | −HSCCl3（三氯甲硫醇）→195 |
| Fludioxonil | 247 | −CHF2O•→180；续 −CO、−•CN→126 |
| Fenaminosulf | 228 | 仅 m/z 80（SO3−• 自由基阴离子） |
| Dichloran | 205 | −•NO→175；−•NO2→159；续 −HCl→123 |
| 5-溴-4′-氯水杨酰胺 | 324 | Br− m/z 79；m/z 126 |
| 3,5-二溴水杨酰胺 | 292 | −HBr→249→−HBr→169；Br− m/z 79 |
| Bensuldazic acid | 281 | m/z 86、132 |
- 判据：负离子卤代酚/水杨酰胺类常以卤素阴离子（Br− 79、I− 127）为强诊断离子。

---

## 4.10 其他抗生素类（页 297-313）

### 4.10.1 驱虫药（Anthelmintics，页 297-299）

#### 4.10.1.1 苯并咪唑驱虫药（页 297）
- 与 4.9.3 相同：含甲基氨甲酸酯基（—NHCOOCH3）者先丢 CH3OH。
| 化合物 | [M+H]+ | 特征碎片 |
|---|---|---|
| mebendazole | 296 | 264（−CH3OH）；苯甲酰阳离子 m/z 105 [C6H5—C=O]+ |
| flubendazole | 314 | 282（−CH3OH）；m/z 123 [FC6H4—C=O]+（4-氟苯甲酰） |
| albendazole | 266 | 234（−CH3OH）；191（续 −C3H7•，丙硫基） |
| fenbendazole | 300 | 268（−CH3OH）；m/z 159 [C7H5N2—N=C=O]+•（1H-苯并咪唑-2-基异氰酸酯分子离子，续丢 C6H5S•） |

- **判定规则**：m/z 159 是苯并咪唑（2-取代）硫醚/亚砜/砜类的通用诊断离子——albendazole 亚砜(282)/砜(298)、oxfendazole(316)、fenbendazole 砜(332) 均出现；"−CH3OH 丢失 + m/z 159" 是兽医残留 SRM 常用组合（Whelan et al., 2010; Chen et al., 2011）。

#### 4.10.1.2 阿维菌素类（Avermectins，页 297-299）
- 骨架：16 元大环内酯，a/b 同系物相差一个 CH2（Δm = **+14.016 Da**），a 组分占 80–90%，靶向分析针对主组分。
- 电离选择：负 ESI 用 [M−H]−；正 ESI 常用 [M+NH4]+（优于 APCI）；分子含 N（selamectin 肟、emamectin 氨基、moxidectin O-甲基肟、eprinomectin 酰胺）时可用 [M+H]+。
- 特征丢失：1 个糖（l-oleandrose C7H14O4）+ NH3：ivermectin B1a 713 [C41H61O10]+；双糖（l-oleandrosyl-l-oleandroside）：569 [C34H49O7]+；螺缩酮碎片（McLafferty + 内酯环重排）307 [C19H31O3]+（m/z 307.227）。doramectin 对应 737 / 593 [C36H49O7]+ / 331 [C21H30O3+H]+。
- SRM 常用离子（表 4.10.1）：
  - +ESI：abamectin 567（双糖）、305（螺缩酮）、145（单糖）；ivermectin 569/307/145；doramectin 593/331/145；selamectin 626/158；moxidectin 528（−C7H12O，C30H42NO7+）、498（−H2C=O）；emamectin 302/158；eprinomectin 330/186。
  - −ESI：abamectin 565、229；ivermectin 567、229；doramectin 591、229；selamectin 750、722；moxidectin 528、247；emamectin 565、242；eprinomectin 565、270（双糖丢失类离子，表 4.10.1）。
- moxidectin（[M+H]+ 640.4）无糖基；emamectin/eprinomectin 断糖苷键、电荷保留在酰氨基糖单元。

#### 4.10.1.3 其他驱虫药（页 298-299）
| 化合物 | [M+H]+ | 特征碎片/丢失 |
|---|---|---|
| tetramisole | 205 | 178（−HCN）；146（−HS=C=N）；123 [C6H5CHSH]+（骨架重排，等效丢 C4H6N2） |
| pyrantel | 207 | 174（−•SH 自由基阳离子）；150（−C2H5N=CH2）；97 [C4H3SCH2]+ 噻吩甲基阳离子；70 [C4H8N]+（嘧啶环断） |
| morantel | 221 | 与 pyrantel 相似，**全部碎片 +14 Da**（188/164/111/70）——电荷保留在噻吩环，3-甲基移位 |
| praziquantel | 313 | 203（丢环己烯 C6H10 + CO）；285（−CO）；83 [C6H11]+ |
| psoralene | 187 | 159（−CO）；143（−CO2）；131（丢 ethenedione O=C=C=O） |

- 负离子：niclosamide（[M−H]− 325）：酰胺 N—C 键断裂丢 C7H3ClO2 → 2-氯-4-硝基苯胺阴离子 m/z 171 [C6H4ClN2O2]−；[M−H]− 与 171 均续丢 HCl → 289 与 135（SRM 用 171/289）。Bromothymol（227）：Br− m/z 79。Nitroscanate（271）：239（−S）；193（−S、−•NO2）；149 [S=C=N—C6H3O]−•（丢 O2N—C6H4•）。Rafoxanide（624）：I− m/z 127；345 [I2C6H3O]−（2,4-二碘苯氧基）。

### 4.10.2 抗原虫/球虫/抗疟药（页 299-304）

#### 4.10.2.1 硝基咪唑类（页 300）
- 核心规律：**−•NO（30 Da）与 −•NO2（46 Da）** 是硝基咪唑类诊断丢失。
| 化合物 | [M+H]+ | 特征碎片 |
|---|---|---|
| dimetridazole | 142 | 112（−•NO）；96（−•NO2）；81（−•NO2、−•CH3）；54 [H2C=N—C=CH2]+ |
| 其羟基代谢物 | 158 | 140（−H2O）；94（−•NO2）；55 [H2C=N—CH=CH2]+• |
| metronidazole | 172 | 128（−CH3CHO）；82 [C4H6N2]+•（2-甲基-1H-咪唑分子离子） |
| 其羟基代谢物 | 188 | 144（−CH3CHO）；126（−H2O）；123（−HNO2、−H2O） |
| ronidazole | 201 | 140（丢氨基甲酸 H2NCOOH）；110（−•NO）；55 |
| ipronidazole | 170 | 124（−•NO2）；109（−•CH3） |
| 其羟基代谢物 | 186 | 168（−H2O）；122（−•NO2） |

#### 4.10.2.2 化学球虫药（页 300-301）
| 化合物 | 离子 | 特征碎片/丢失 |
|---|---|---|
| amprolium | M+ 243 | 94 [CH3—C5H4N+H]+ 与 150 [C8H12N3]+（吡啶鎓 N—C 键两侧互补）；122（150 −C2H4） |
| cyromazine | [M+H]+ 167 | 125（1,3,5-三嗪环丢 HN=C=NH）；108 [C5H6N3]+（−NH3）；85 [C2H5N4]+（−C3H4）；60 [H2NCNHNH2+H]+（质子化胍） |
| diaveridine | 261 | 246（−•CH3）；245（−CH4）；217（−CO）；123 [C5H7N4]+（2,4-二氨基嘧啶-5-基甲基阳离子）；81 [C4H5N2]+（−HN=C=NH） |
| ethopabate | 238 | 206（−CH3OH，取代苯甲酰阳离子）；178（−C2H4）；164（丢 H2C=C=O）；136 [C7H6NO2]+ |
| robenidine | 334 | 155/178（胍基 C—N 断）；195/138（肼基 N—N 断） |
| halofuginone | +: 414 | 396（−H2O）；100 [C5H10NO]+（3-羟基哌啶-2-基鎓）；138 [C8H12NO]+（丢喹唑啉酮基）；120（−H2O） |
| halofuginone | −: 412 | 313（丢哌啶-3-醇环）；271（−H2C=C=O）；257 [C8H4BrClN2O−H]−（7-溴-6-氯喹唑啉-4-酮脱质子）；Br− 79 |
| diclazuril | −: 405 | −CO、−HN=C=O→334；−Cl•→299；−HCl→263 |
| dinitrocarbanilide | −: 301 | 137 [O2NC6H4NH]−（4-硝基苯胺阴离子）；107（−•NO）。nicarbazin = dinitrocarbanilide + 4,6-二甲基-1H-嘧啶-2-酮 |
| nitromide | −: 210 | 167（−HN=C=O）；137（−•NO）；91（−•NO2）；63 [C5H3]−（−CO） |

#### 4.10.2.3 离子载体球虫药（聚醚离子载体，页 301-304）
- 骨架：羧酸 + 多个环醚单元；以 **[M+Na]+** 分析；[M+Na]+ 常见 **−H2O 与/或 −CO2**。
- maduramicin（939）：877（−H2O、−CO2）；397 [C18H30O8+Na]+（dioxaspiro 仲碳处 C—O/C—C 断，电荷保留在含羟基四氢吡喃环碎片）。
- 含酮基者（lasalocid A 613、salinomycin 773、narasin A 787）：断羰基 α,β-C—C 键：salinomycin/narasin → 531 [C29H48O7+Na]+ 与 431 [C23H36O6+Na]+；lasalocid A → 377 [C21H38O4+Na]+。
- monensin A（693）：m/z 479 有三种互斥结构——479.262 [C24H40O8+Na]+（初判）、**准确质量（FT-ICR）证实** 479.298 [C25H44O7+Na]+（dioxaspiro + 羟基四氢吡喃）、[M+H]+（671）给出 479.337 [C28H47O6]+。
- 负离子：lasalocid A（[M−H]− 589）：断酮基 α,β-C—C 键 → 235 [C13H15O4]−；−CO2→191；121 [C8H9O]−（2,5-二甲基苯氧基）。

#### 4.10.2.4 抗疟药（页 303-304）
- 骨架：多数以喹啉环为基础；正离子为主。
| 化合物 | [M+H]+ | 特征碎片 |
|---|---|---|
| quinine | 325 | 307（−H2O）；172 [C11H10NO]+（6-甲氧基喹啉-4-基甲基阳离子）；160 [C10H9NO+H]+（丢 2-乙烯基奎宁环） |
| mefloquine | 379 | −H2O；连续 3 次 −HF；84 [C5H9N+H]+（四氢吡啶）；(−) 377：294（丢 C5H9N）；274（−HF）；264（−H2C=O）；224（−CHF3）；CF3− m/z 69 |
| chloroquine | 320 | 179 [C9H7ClN2+H]+（7-氯喹啉-4-胺，断 C4—N1 键）+ 互补 142 [C9H20N]+（5-(二乙氨基)戊-2-基鎓）；247（丢 (C2H5)2NH）；86 [(C2H5)2N=CH2]+ |
| hydroxychloroquine | 336 | 与 chloroquine 对应碎片 **+16 Da**：158 [C9H20NO]+、102 |
| piperaquine | 535 | 164 [C9H6ClN+H]+（7-氯喹啉）；288 [C16H19ClN3]+；260 [C14H15ClN3]+（哌嗪 β-C—C 断）；245 [C13H12ClN3]+•；217 [C12H10ClN2]+、205 [C11H9ClN2+H]+（哌嗪跨环） |
| proguanil | 254 / 252 | 正/负离子均在胍基内断键（+：153、170；−：102、126、151、168、83） |

- 判据：4-(N-取代-4-氨基)-7-氯喹啉类（chloroquine/hydroxychloroquine）→ 断喹啉 C4—N1 键产生互补离子对（179+142，羟基化者 158+102）。

- phlorizin（[M−H]− 435）：273（丢脱氢葡萄糖 C6H10O5）；167 [C8H7O4]−（续丢 H2C=C6H4=O）；125 [(HO)2C6H3O]−（丢 H2C=C=O）。

### 4.10.3 抗病毒药（页 304-309）

#### 4.10.3.1 核苷类逆转录酶抑制剂 NRTIs（页 305-307）
- 核心规律（正离子）：**丢 N9 取代基、电荷保留在核碱基**——产生"质子化核碱基"类特征离子：
| 核碱基碎片 | m/z | 组成 | 化合物（[M+H]+） |
|---|---|---|---|
| 5-甲基-(1H,3H)-嘧啶-2,4-二酮 | 127 | [C5H6N2O2+H]+ | zidovudine (268)、stavudine (225) |
| 9H-嘌呤-6-醇（次黄嘌呤） | 137 | [C5H4N4O+H]+ | didanosine (237) |
| 4-氨基-1H-嘧啶-2-酮（胞嘧啶） | 112 | [C4H5N3O+H]+ | zalcitabine (212)、lamivudine (230) |
| 2-氨基-6-(N-环丙基氨基)-9H-嘌呤 | 191 | [C8H10N6+H]+ | abacavir (287) |
| 4-氨基-5-氟-1H-嘧啶-2-酮 | 130 | [C4H4FN3O+H]+ | emtricitabine (248) |
| 2-氨基-9H-嘌呤-6-酮（鸟嘌呤） | 152 | [C5H5N5O+H]+ | entecavir (278) |
| 腺嘌呤 | 136 | [C5H5N5+H]+ | tenofovir (288)、adefovir (274) 等 |

- 负离子（不相似）：zidovudine（266）：223（−HN3 叠氮酸）；didanosine（235）：135 [C5H4N4O−H]−、192（−HN=C=O）、92；zalcitabine（210）：167（retro-Diels–Alder 丢 HNCO）；stavudine（223）：193（−H2C=O）、150（−HNCO）、122（−CO）；lamivudine（228）：168（丢 ethene-1,2-二醇 C2H4O2）、135 [C6H5N3O]+•（−•SH）。
- **磷酸化代谢物（一磷酸/二磷酸/三磷酸）：负离子 SRM [M−H]− → 公共碎片 m/z 159 [HO6P2]−**（Becher et al., 2002）。
- tenofovir（288）：270（−H2O）；206（丢磷酸 H3PO3）；176（−H2C=O，SRM 首选产物离子）；136（腺嘌呤）。adefovir（274）同型：256/192/162/136。

#### 4.10.3.2 非核苷类逆转录酶抑制剂 nNRTIs（页 307）
- efavirenz（316，+）：−CO2→272；−Cl•→237；−C2H4→244（**SRM 常用产物离子**）；−H2O→298；−HF→278。(−) 314：−CHF3→244；CF3− m/z 69；250（丢 C5H4，苯并噁嗪酮 C4 取代基）。
- nevirapine（267）：−•C3H5（环丙基自由基）→226；−CO→198 [C11H10N4]+•；高碰撞能断 1,4-二氮杂䓬酮环 → 质子化吡啶 m/z 80 [C5H5N+H]+。

#### 4.10.3.3 蛋白酶抑制剂（页 307-308）
- 规律：主要断胺/酰胺部位的 C—N 键；**断裂位置与电荷保留不可预测**（无普适诊断离子）。
- indinavir（614，+）：−N-叔丁基甲酰胺 (CH3)3CNHCHO→513；−2-氨基茚满-1-醇 C9H11NO→465；双丢→364；哌嗪 N4—C（吡啶-3-基甲基）断 → 92 [C5H4NCH2]+ 与 421 [C25H31N3O3]+•；哌嗪 N1—C（异丙基）断 → 277 [C15H24N4O+H]+ 与 338 [C21H24NO3]+；97 [C5H9N2]+；188 [C12H14NO]+。(−) 612：275、463。
- 负离子 saquinavir（669）：268、113、383、497。

#### 4.10.3.4 其他抗病毒药（页 308-309）
- 鸟嘌呤类（aciclovir 226 / ganciclovir 256 / penciclovir 254 / valaciclovir 325 / valganciclovir 355）：**公共碎片 = 质子化鸟嘌呤 m/z 152 [C5H5N5O+H]+**（丢 N9 取代基）；互补 O-取代亚甲基氧鎓：valaciclovir 174 [C8H16NO3]+、valganciclovir 204 [C9H18NO4]+；两者共同：72 [C4H9N+H]+（2-甲基丙烷-1-亚胺）。
- famciclovir（322）：280（−H2C=C=O）；262（−CH3COOH）；220/202（续丢）；136 [C5H5N5+H]+（2-氨基嘌呤）。
- Herpes NRTIs：vidarabine（268）：136（腺嘌呤）；idoxuridine（355）：239（质子化 5-碘尿嘧啶 [C4H3IN2O2+H]+）。负离子：trifluiridine（295）：179（脱质子 5-(三氟甲基)尿嘧啶）；brivudine（331）：216 [C6H5BrN2O2−H]−（丢二脱氧核糖 C5H8O3），**主碎片 Br− m/z 79**；idoxuridine（353）：237，**主碎片 I− m/z 127**。
- ribavirin（245）：113 [C3H4N4O+H]+（丢 N1 取代基）；97 [C2H2N3—C=O]+（−NH3）；70 [C2H3N3+H]+（−HN=C=O）。
- amantadine（152）/rimantadine（180）：主要 −NH3。
- moroxydine（172）：−NH3→155；−HN=C=NH→130；互补对：60 [H2NCNHNH2+H]+ + 113 [C5H8N2O+H]+（N-氰基吗啉）；85 [C2H4N4+H]+ + 88 [C4H9NO+H]+（吗啉）；113 续丢 CH3CHO→69 [CH3CH=N—C≡N+H]+。
- oseltamivir（313）：−NH3→296；丢 O-3-戊基为戊烯 C5H10→243；243 −H2O→225、−NH3→208、丢 H2C=C=O→166 [C9H11NO2+H]+（乙基 4-氨基苯甲酸酯）。

### 4.10.4 防腐剂与消毒剂（页 309-312）

#### 氯/溴代酚类（负离子，表 4.10.2）
- 规律：**常丢 HCl / HBr**；卤代酚氧阴离子（[ClxC6HyO]− 系列）为诊断离子。
| 化合物 | [M−H]− | 特征碎片/丢失 |
|---|---|---|
| chlorocresol | 141 | 105（−HCl）；77（−HCl、−CO） |
| chloroxylenol | 155 | 119（−HCl） |
| chlorindanol | 167 | 131（−HCl）；130（−HCl、−H•） |
| chlorcarvacrol | 183 | 147（−HCl）；105（−HCl、−C3H6）；77（再 −CO） |
| chlorophene | 217 | 181（−HCl）；153（−HCl、−CO）；101 [C8H5]− |
| chlorquinaldol | 226 | 162（−HCl、−CO） |
| dichlorophene | 267 | 231（−HCl）；127 [ClC6H4O]− |
| triclosan | 287 | 161 [Cl2C6H3O]−（2,4-二氯苯氧基，断二芳醚 C—O）；142 [C6H3ClO2]−•（4-氯苯醌分子离子） |
| bithionol | 353 | 192 [C6H2Cl2OS]−•（2,4-二氯-o-硫代醌）；161 [Cl2C6H3O]−；125（192−HCl）；89（125−HCl） |
| dibromsalicil | 397 | 199 [BrOHC6H3CO]−；171（−CO）；Br− 79 |
| hexachlorophene | 403 | 367（−HCl）；331（−2HCl）；303（−2HCl、−CO）；195 [Cl3C6H2O]−；159（195−HCl） |
| tetrabromo-o-cresol | 419 | 339（−HBr）；Br− 79 |
| bromchlorophene | 423 | 387（−HCl）；343（−HBr）；205 [BrClC6H3O]−；125（205−HBr）；Br− 79 |

- thymol（149）：134（−•CH3）；133（−CH4）；107（丢丙稀 CH3CH=CH2）。
- gallic acid（169）：125（−CO2）；97（−CO）；79（−HCOOH）。
- nitroxoline（189）：159（−•NO）；143（−•NO2）；115（−CO）。
- dibromophenolsulfonic acid（328）：249（−Br•）；Br− 79；220（−HBr、−CO）；157 [C5H2BrO]−（−SO2）。diiodophenolsulfonic acid（425）：298（−I•）；I− 127；234（−SO2）；171 [C6H3O4S]−。

#### 季铵类消毒剂（正离子）
- 规律：除长烷基链丢失外几乎无碎片。
- mecetronium（M+ 298）：74 [(CH3)2NC2H5+H]+（丢十六碳烯）。
- benzododecinium（M+ 304）：212（丢甲苯 C6H5CH3）；91 [C7H7]+（tropylium）；58 [(CH3)2N=CH2]+。
- cetylpyridinium（M+ 304）：80 [C5H5N+H]+（丢十六碳烯）。

#### 其他
- benzylcinnamate（239）：193 [C15H13]+（丢 HCOOH，苄基骨架重排）；105 [C6H5—C=O]+（丢 3-苯基丙-2-烯-1-醇）；161（−C6H6）；133（丢苯甲醛 C6H5CHO）；91 tropylium；117 [C9H9]+。
- trichlocarban（315）：162 [Cl2C6H3NH2+H]+（3,4-二氯苯胺）；128 [ClC6H4NH2+H]+（4-氯苯胺，尿素羰基两侧 N—C 断）；93（−Cl•）。
- aminoquinuride（373）：200 [C11H9N3O+H]+（6-异氰酸基-2-甲基喹啉-4-胺）；174 [C10H11N3+H]+；两者续丢 HNCO 或 NH3 → 157 [C10H9N2]+。
- chlorhexidine（505）：先丢 1 或 2 个 4-氯苯胺基 → 378 与 251，随后小分子丢失。

---

## 4.11 农药（页 315-349）

### 4.11.1 三嗪类除草剂（页 315-317）

#### 骨架特征
- 1,3,5-三嗪环；三类：氯三嗪、甲硫基三嗪、甲氧基三嗪。仅正离子模式（ESI 或 APCI），[M+H]+。
- **核心位移规律（表 4.11.1）**：最大烷基优先以烯烃形式先丢——异丙基先于乙基（CH3CH=CH2 先于 C2H4）；仲丁基以丁烯 C4H8、叔丁基以 2-甲基丙烯 (CH3)2C=CH2 丢，均先于乙基。系列碎片命名：F1 = [M+H]−（R1−H）；F2a = F1 −（R2−H）；F2b = F1 − HCl（氯）/CH3SH（甲硫基）/CH3OH（甲氧基）；F2b1 = F2b −（R2−H）；F2b2 = F2b − HN=C=NH；F2c = F1 − HN=C=NH；F2c1 = F2c −（R2−H）。

#### 特征碎片离子
| m/z | 组成 | 指征 | 备注 |
|---|---|---|---|
| 68 | [C2H2N3]+ | 2-氨基-1,3,5-三嗪鎓 | 三嗪类共有；可经 CH3CH=CH2 + HN=C=NH + C2H4 + HCl 任意次序组合得到 |
| 138 | [C5H8N5]+ | 丢 HCl 后 4-(N-乙氨基)三嗪-6-基鎓 | 氯三嗪 F2b（乙基 + 异丙基取代）；甲硫基/甲氧基类为 F2b 基 |
| 146 | [C3H4ClN5+H]+ | F2b−C2H4，6-氯-2,4-二氨基三嗪 | 氯三嗪 F2a |
| 132 | [C4H7ClN3]+ | F2c：开环丢 HN=C=NH（保 Cl） | 氯三嗪 |
| 104 | [C2H3ClN3]+ | F2c1：132−C2H4 | 氯三嗪 |
| 110 | [C3H4N5]+ | F2b1：138−C2H4 | 三类共有 |
| 96 | [C4H6N3]+ | F2b2：138−HN=C=NH | 三类共有 |
| 79 | [H2NCCl=NH2+H]+ | 质子化氯甲脒 | 氯三嗪 |
| 71 | [N≡C—NHCH2CH3+H]+ | 质子化乙基氰酰胺 | 三类共有 |
| 43 | [C3H7]+ | 异丙基碳正离子 | 氯三嗪（isopropyl 取代） |
| 91 | [NH2CNHSCH3+H]+ | 质子化 S-甲基异硫脲 | 甲硫基三嗪 |
| 74 | [CH3S=C=N+H]+ | 质子化硫氰酸甲酯 | 甲硫基三嗪 |
| 57 | [C4H9]+ | 丁基碳正离子 | 仲/叔丁基三嗪（sebutylazine/terbuthylazine/terbutryn） |
| 62 | [ClCN+H]+ | — | trietazine |
| 99 | [C5H11N2]+ | — | trietazine |
| 75 / 114 / 86 | — | 甲氧基三嗪特有（114/86 涉及甲氧基上异常 :CH2 丢失） | atraton 等 |

- **甲硫基三嗪**（ametryn 228）：F1 186（−C3H6）；F2a 158 [C4H7N5S+H]+；F2b 138（−CH3SH）；F2c 144 [C5H9N3S+H]+；F2c1 116 [C3H5N3S+H]+。
- **甲氧基三嗪**（atraton 212）：F1 170；F2a 142 [C4H7N5O+H]+；F2b 138（−CH3OH）；F2c 128 [C5H9N3O+H]+；F2c1 100 [C3H5N3O+H]+。
- cyanazine（241）：竞争性 −HCN→214、−HCl→205、−C4H5N（甲基丙烯腈）→174；174 续 −HN=C=NH→132、−C2H4→146。
- prometryn（242）：第一烷基丢失后可能有两个 42 Da 丢失（HN=C=NH 或第二个 C3H6）——**准确质量（差 0.025 Da）证明只有 C3H6 丢失**（丢 HN=C=NH 需破坏芳香性与开环）；HN=C=NH 丢失仅在低碰撞能、C3H6 丢失仅在高碰撞能观察到。

#### 判定规则
- 正离子谱中同时见 m/z 68（或 110/96）系列 + 71 + 43/57 → 三嗪除草剂；根据 F2b 丢失类型（HCl/CH3SH/CH3OH）区分氯/甲硫基/甲氧基三嗪。
- 氯代三嗪推荐实践：(1) 分别采集 35Cl 与 37Cl 前体离子谱；(2) 选完整前体离子同位素簇；(3) 离子阱 MSn 逐级裂解。
- 烷基丢失顺序（最大烷基优先）是取代基判别依据（表 4.11.1 可按 [M+H]+、R1、R2 查 F 系列）。

### 4.11.2 氨基甲酸酯类（页 317-322）

#### 骨架特征
- 通式 R1OCONR2R3；亚类：N-甲基氨基甲酸酯（R1OCONHCH3）、肟-N-甲基（R1R2C=NOCONHCH3）、N,N-二甲基、苯氨基甲酸酯（carbanilate，R1R2NOCOR3，R1 苯基）、S-硫代/O-硫代/二硫代氨基甲酸酯。
- 热不稳定 → LC–MS 为方法（正 ESI）；源内 CID 易碎。**类特征丢失：CH3N=C=O（57 Da，甲基异氰酸酯）**。

#### 4.11.2.1 N-甲基氨基甲酸酯（表 4.11.2）
| 化合物 | [M+H]+ | −57 Da | 次级碎片 |
|---|---|---|---|
| metolcarb | 166 | 109 | 91（109−H2O）；81（109−CO） |
| carbaryl | 202 | 145 | 127（−H2O）；117（−CO） |
| promecarb | 208 | 151 | 109（151−CH3CH=CH2）；91；81 |
| aminocarb | 209 | 152 | 137（−•CH3）；122 |
| carbofuran | 222 | 165 [C10H12O2+H]+ | 123 [(HO)2C6H3CH2]+（165−CH3CH=CH2）；137 [C8H8O2+H]+ |
| bendiocarb | 224 | 167 | 109（167−(CH3)2C=O）；81 |
| dioxacarb | 224 | 167 | 123（167−C2H4O）；95 |
| methiocarb | 226 | 169 | 121（169−CH3SH） |

- 化合物特有竞争：fenobucarb（208）丢丁烯 C4H8 的离子丰度高于丢 CH3N=C=O；随后质子化苯酚 m/z 95 为基峰。isoprocarb（194）/propoxur（210）：CH3N=C=O 与丙烯丢失竞争 → 95 [C6H5OH+H]+（isoprocarb）或 111 [C6H6O2+H]+（邻苯二酚，propoxur）。ethiofencarb（226）：先丢 C2H5SH 后丢 CH3N=C=O → 164 [CH3NHOCOC6H4—CH2]+、107 [HOC6H4CH2]+；亚砜（242）中 CH3N=C=O 丢失占优；砜（258）仅 CH3N=C=O 丢失。

#### 4.11.2.2 肟-N-甲基氨基甲酸酯
- 规律：裂解由肟基主导而非氨基甲酸酯基。
- aldicarb（191）：116 [CH3SC(CH3)2C≡N+H]+（丢甲基氨基甲酸 CH3NHCOOH）；89 [CH3SC(CH3)2]+；70 [C4H8N]+（2-甲基丙腈鎓）；61 [CH3SCH2]+。
- methomyl（163）：88 [CH3SNHCCH2]+（丢 CH3NHCOOH）；106 [C3H8NOS]+（丢 CH3N=C=O）；58 [CH3NH—C=O]+（甲基氨基酰基阳离子）。
- oxamyl（220）：仅两个碎片——72 [(CH3)2N—C=O]+（二甲氨基酰基）与 90 [(CH3)2NCOOH+H]+（丢 CH3N=C=O + 重排丢 CH3S=C=N 后生成）。

#### 4.11.2.3 N,N-二甲基氨基甲酸酯
- pirimicarb（239）：初级碎片 195（丢 CO2，需二甲氨基重排）与 182（丢 CH3N=C=O，需甲基重排至环）；次级 72、137、109、85。

#### 4.11.2.4 苯氨基甲酸酯（carbanilates）
- propham（180）：138、120、92（连续丢丙烯、H2O、CO）。
- chlorpropham（[M−H]− 212）：152 [ClC6H3—N=C=O]−（丢异丙醇 (CH3)2CHOH）；互补异丙氧基阴离子 59 [C3H7O]−；126 [ClC6H4NH]−（3-氯苯胺阴离子）；57 [C3H5O]−。
- desmedipham/phenmedipham（301）：丢苯基异氰酸酯 C6H5—N=C=O → 182 [C9H11NO3+H]+；丢异氰酸甲苯酯 CH3C6H4—N=C=O → 168 [C8H9NO3+H]+；共有 (3-羟基苯氨基)酰基阳离子 136 [HOC6H4NH—C=O]+；136 −CO→108 [C6H6NO]+；desmedipham 的 182 续丢 H2O→164 或 C2H4→154。

#### 4.11.2.5 硫代氨基甲酸酯
- ethiolate（162）：72 [C4H10N]+（N-乙基乙亚胺鎓，断羰基 C—N）；89 [C2H5S—C=O]+（乙硫基酰基，断羰基 C—S）；100 [(C2H5)2N—C=O]+；134（−C2H4）。
- orbencarb（258）：125 [ClC6H4CH2]+（2-氯苄基阳离子）；100；72（−C2H4）。prosulfocarb（252）/thiobencarb（258）同型。

### 4.11.3 季铵类除草剂（页 322-323）

#### 骨架特征
- 预成阳离子 M+；正离子 ESI 首选。chlormequat = [(CH3)3NCH2CH2Cl]+（M+ 122）；paraquat [C12H14N2]2+（m/z 93.058）与 diquat [C12H12N2]2+（m/z 92.050）为双季铵双电荷阳离子。

#### 特征碎片离子
| m/z | 组成 | 指征 |
|---|---|---|
| 58 | [(CH3)2N=CH2]+ | N,N-二甲基亚甲胺鎓：chlormequat（丢 C2H5Cl）；亦见于苯扎度铵等季铵 |
| 59 | [(CH3)3N]+• | chlormequat（丢 •CH2CH2Cl） |
| 63 | [ClCH2CH2]+ | 2-氯乙基阳离子（电荷迁移）chlormequat |
| 93 / 92 | [C12H14N2]2+ / [C12H12N2]2+ | paraquat / diquat 双电荷母体 |
| 186 / 184 | [Cation+e−]+• | paraquat / diquat 单电子还原离子 |
| 185 / 183 | [Cation−H]+ | paraquat / diquat（溶剂含 NH3/铵时质子转移产） |
| 171 | [Cation−CH3]+ | paraquat |
| 170 | [C11H10N2]+• | paraquat 185 −•CH3 |
| 158 | [C11H12N]+ | paraquat 185 −HCN |
| 143 | [C10H9N]+ | paraquat 185 −•CH3 −HCN |
| 157 | [C10H8N2+H]+ | diquat 183 −C2H2（乙炔） |
| 130 | [C9H7N+H]+ | diquat 183 −C2H2 −HCN |

#### 判定规则
- 双电荷母体（m/z 93.058 paraquat / 92.050 diquat）出现即判类；[Cation−H]+ 作前体时 paraquat 的 170/158/143 与 diquat 的 157/130 系列可直接区分二者。
- 溶剂效应：乙酸/乙酸钠中 [Cation]2+ 为基峰；含铵时 [Cation−H]+ 为基峰。
- D9-chlormequat 中 m/z 58/59 丰度反转（D 重原子效应，H 重排变难）；D4-chlormequat 无此效应。

### 4.11.4 有机磷农药 OPP（页 323-329）

#### 骨架特征
- 六亚类：二甲基/二乙基磷酸酯（P=O）、磷酸硫代酯（P=S）、磷酸二硫代酯（P=S,S）；P=S/P=O 键为核心。
- 正离子（ESI 或 APCI）为主；负离子主要用 APCI。

#### 特征碎片离子（正离子，表 4.11.3）
**(a) 磷酸酯**：二甲基：127.015 [(CH3O)2HOP=O+H]+；109.005 [(CH3O)2P=O]+；94.989 [CH3OHOP=O]+；80.974 [(HO)2P=O]+；78.994 [CH3OP=O+H]+；64.979 [HOP=O+H]+。二乙基：155.047 [(CH3CH2O)2HOP=O+H]+；127.015 [CH3CH2O(HO)2P=O+H]+；98.984 [(HO)3P=O+H]+；80.974。
**(b) 磷酸硫代酯**：二甲基：124.982 [(CH3O)2P=S]+；110.966 [(CH3O)HOP=S]+；109.005 [(CH3O)2P=O]+；78.994；154.993 [(CH3O)2P=SOCH2]+。二乙基：153.012 [(CH3CH2O)2P=S]+；124.982 [(CH3CH2O)HOP=S]+；96.951 [(HO)2P=S]+；80.974；64.979。
**(c) 磷酸二硫代酯**：二甲基：124.982；110.966；78.994；170.970 [(CH3O)2P=SSCH2]+。二乙基：158.970 [(CH3CH2O)HOHSP=S+H]+；153.012；124.982；96.951；199.001 [(CH3CH2O)2P=SSCH2]+（续 −2×C2H4 → 171、143）；170.970 [CH3CH2OHOP=SSCH2]+；142.938 [(HO)2P=SSCH2]+。

#### 特征中性丢失（正离子，表 4.11.3）
| 质量差 | 组成 | 指征 |
|---|---|---|
| 32.026 | CH3OH | 二甲酯（高 m/z 端首次丢失） |
| 28.031 | C2H4 | 二乙酯（McLafferty 型六元环 H 重排）；−56.063 第二次 C2H4；−74.073 再 −H2O |
| 126.008 | C2H7O4P（二甲基磷酸氢） | 磷酸酯，P—O 断、电荷留取代基 |
| 142 / 141.985 | C2H7O3PS（二甲氧基硫代磷酸氢） | 磷酸硫代酯 |
| 158 / 157.963 | C2H7O2PS2（二甲氧基二硫代磷酸氢） | 磷酸二硫代酯 |
| 136.029 | C4H9O3P（2-乙氧基-1,3,2-二氧杂磷杂环戊烷） | 二乙酯芳基取代（也见于 thiono–thiolo 重排后） |
| 154.040 | C4H11O4P（磷酸氢二乙酯） | 二乙酯烷基取代 |
| 152.006 | C4H9O2PS（2-乙氧基-1,3,2-氧杂硫杂磷杂环戊烷） | 二乙基硫代磷酸酯芳香取代（thiono–thiolo 重排产物对） |
| 155 / 171 / 199 | [(CH3O)2POOCH2]+ / [(CH3O)2PSOCH2]+ / [(CH3CH2O)2PSSCH2]+ | **CH2 桥接型**（azamethiphos、demeton-S-methyl、azinphos-methyl、formothion、thiometon、大多数二乙基二硫代酯）：断 CH2 与取代基间 C—C 键、电荷留 (硫代)磷酸基 |

#### 类内位移规律
- 二甲基 ↔ 二乙基：P 中心碎片离子系列按 +28 Da（2×CH2）平移（如 109/125 ↔ 153 等，见表 4.11.3 两列）。
- thiono–thiolo 重排：质子化二乙基磷酸硫代酯（芳香取代）中，离子对差 +16 Da（O—H 变 S—H）：diazinon 153 [C8H12N2O+H]+ ↔ 169 [C8H12N2S+H]+；配对中性丢失 152/136 Da。见于 bromophos-ethyl、chlorpyriphos、chlorthiophos、coumaphos、pirimiphos-ethyl、quinalphos、triazophos、pyridafenthion、pyrazophos、dichlofenthion。
- diazinon（305）全谱示例：277（−C2H4）、249（−C2H4）、231（−H2O）；低端 97 [(HO)2P=S]+、115 [(HO)3P=S+H]+、125 [CH3CH2OHOP=S]+、153（P—O 断电荷留嘧啶环）、169（thiono–thiolo）。

#### 负离子模式（表 4.11.4）
| 类 | 特征阴离子 | m/z | 中性丢失（Da） | 其他 |
|---|---|---|---|---|
| (CH3O)2-磷酸硫代酯 | [(CH3O)2POS]− | 140.978 | C2H5O2PS，123.975 | **[M−CH3]−•**（非 [M−H]−） |
| (C2H5O)2-磷酸硫代酯 | [(C2H5O)2POS]− | 169.009 | C4H9O2PS，152.006 | [M−H]− 及 [M−H−C2H4]− |
| (CH3O)2-磷酸二硫代酯 | [(CH3O)2PSS]− | 156.955 | C2H5OPS2，123.975 | [M−CH3]−• |
| (C2H5O)2-磷酸二硫代酯 | [(C2H5O)2PSS]− | 184.987 | C4H9OPS2，152.006 | [M−H−C2H4]− |

- **判定规则**：负离子模式中，二甲酯类 OPP 出现 [M−CH3]−•（−15 Da）而非 [M−H]−；二乙酯类出现 [M−H]− 与 [M−H−C2H4]−（−28 Da）。
- 实例：quinalphos（297）：269（−C2H4）、169 [(CH3CH2O)2PSO]−、145 [C8H5N2O]−（喹喔啉-2-氧化物阴离子）。bromophos methyl（364 Da）：[M−CH3]−• 349、239 [BrCl2C6H2O]−（4-溴-2,5-二氯苯氧基）、141 [(CH3O)2PSO]−。phosalone（366）：168 [C7H4ClNO2−H]−（N—C 断）、185 [(CH3CH2O)2PSS]−（C—S 断）。azinphos-methyl（316）/azinphos-ethyl（344）/terbufos（288）/ethion（384）：以 m/z 157/185 [(CH3O)2PSS]−/[(C2H5O)2PSS]− 为前体；157 → 142 [CH3O2PS2]−•（−CH3•）、111 [OPS2]−、95 [PS2]−、79 [OPS]−；185 → 111、95、79、157 [CH3CH2OPOS2]−（−C2H4）。
- dimethoate（229 Da）：无 [M−H]−，[M−CH3]−• 214；104 [CH3NHCOCH2S]−、141（[PSH2(OCH3)2CH2]− 或 [(CH3O)2PSO]−，需准确质量确认）；正离子 230：143 [C2H8O3PS]+（质子化二甲氧基硫代磷酸氢，分子内 O 重排）。

#### 草甘膦类（负离子）
- glyphosate（[M−H]− 168）：150（−H2O）；124（−CO2）；110（丢 oxiran-2-one C2H2O2）；81 [H2PO3]−。SRM 常用：150、124、79 [PO3]−、63 [PO2]−。
- AMPA（110）：79 [PO3]−、81 [H2PO3]−。
- glufosinate（180）：163（−NH3）；162（−H2O）；136（−CO2）；135（−•CO2H）；134（−HCOOH）；119（−NH3、−CO2）；95 [C2H8PO2]−。SRM：85（丁-2-烯酸阴离子，丢 CH3PO2 + NH3）、95。
- MPPA（151）：107 [C3H9O2P]−（−CO2）、133（−H2O）。

### 4.11.5 脲类除草剂（页 329-334）

#### 4.11.5.1 苯基脲类（页 329-331）
- 通式 C6H5NHCON'CH3R2；多为 N',N'-二甲基（diuron 型），也有 N'-甲基-N'-甲氧基（linuron 型）、N'-甲基-N'-丁基（neburon 型）。正离子 [M+H]+/[M+Na]+；酰胺-亚胺醇互变异构使负离子亦可（[M−H]− 及乙酸/甲酸加合物）。
- **类特征碎片（表 4.11.5）**：F2 = [(CH3)2N—C=O]+（m/z 72，二甲基）；F4 = [(CH3)2NH2]+（m/z 46）；F3 = [Cl2C6H3NH—C=O]+（m/z 188，丢 (CH3)2NH）；F1 = [Cl2C6H4N]+（m/z 160，丢 (CH3)2NCHO）。
- **互补离子规则**：F1+F2 之和 = [M+H]−1（直接断裂）；F3+F4 之和 = [M+H]+1（H 重排断裂）。
- 各化合物（表 4.11.5）：monuron（199）：126/72/154/46；isoproturon（207）：134/72/162/46 及 165（−C3H6）；chlortoluron（213）：140/72/168/46；metoxuron（229）：156/72/149（F3−Cl•）；fluometuron（233）：160/72/188/46 及 213（−HF）、168（F3−HF）、140（F1−HF）；bromuron（243）：170/72/198/46。
- **N'-甲基-N'-甲氧基型**（monolinuron 215 / linuron 249 / metobromuron 259 / chlorbromuron 293）：F2 m/z 88、F4 m/z 62、F3 m/z ([M+H]−61)、F1 m/z ([M+H]−89)；另有 −CH3OH 及随后的 −Cl•（或 −Br•）丢失：monolinuron 183→148；linuron 217→182；metobromuron 227→148（227−Br•）；chlorbromuron 261→226（−Cl•）、182（−Br•）、125（F1−Br•）。
- 特有丢失：isoproturon −C3H6；fluometuron −HF；buturon（237）−•CH3→222、丢丁-1-炔-3-烯 C4H4→185；neburon（275）：160/114/188/88 及 57 [C4H9]+。
- **负离子**：N',N'-二甲基类（diuron 231 等）：两个最强碎片为连续丢 (CH3)2NH 和 HCl（diuron：186 与 150）；N'-甲基-N'-甲氧基类：无 (CH3)2NH 丢失，改为少量 CH3OH 与 H2C=O 丢失。

#### 4.11.5.2 其他脲类除草剂（页 331-332，表 4.11.6）
- 规律：与苯基脲相反，脲基两个 N—C 断裂**均为 H 重排**；除 cycluron 外均观察到质子化胺 [R1NH2+H]+（F1）。
- difenoxuron（287）：214/72/123 [CH3O=C6H4=O]+；chloroxuron（291）：218/72/164 [C9H12N2O]+•（丢 ClC6H4O• 均裂）。
- 噻二唑/吡唑取代：thidiazuron（221）：94/102；azoluron（231）：94/138/112（110=F2−C2H4、84=F4−C2H4）；siduron（233）：94/120/137（−C7H12）/97 [C7H13]+；cycluron（199）：72/111 [C8H15]+/89（−C8H14）；benzthiazuron（208）：151/177；methabenzthiazuron（222）：165/150（F1−CH3•）/124 [C6H6NS]+；tebuthiuron（229）：172/157/116（F1−C4H8）；thiazafluron（241）：184/164（F1−HF）/111 [C2H2F3N2]+/91 [C2HF2N2]+/74 [C2H4NS]+。
- pencycuron（329）：261（丢环戊烯 C5H8）；125 [ClC6H4CH2]+；218 [C13H12ClN+H]+（丢环戊基异氰酸酯 C5H9—N=C=O，苄基迁移重排）。

#### 4.11.5.3 苯甲酰基苯基脲类（页 332-334）
- 骨架 R1CONHCON'HR2（R1 = 二氟苯基）；**主要负离子模式**（SQ 用 [M−H]− 与 [M−H−HF]−；TQ 用 SRM）；**多次 HF 丢失常见**：triflubenzuron（379）丢 1-2 HF；flufenoxuron（487）丢 1-2 HF 后 HCl；hexaflumuron（460）1 HF 后 HCl。
- 负离子类特征（表 4.11.7）：F1 [F2C6H3]− m/z 113（2,6-二氟苯基）；F2 [F2C6H3CONH]− m/z 156（二氟苯甲酰胺）；F3 [Cl2C6H3NO]−• m/z 175（均裂丢 •CF2CHF2）；F4 [C8H4Cl2F4NO]− m/z 276（苯胺阴离子，N′—C 断）；F5 [CHF2CF2O]− m/z 117（四氟乙醇阴离子，芳基 C—O 断）。
  - chlorfluazuron（538）：113、175、355 [C12H5Cl3F3N2O]−、196 [C6H2ClF3NO]−；diflubenzuron（309）：156；flufenoxuron（487）：113、156、304 [C13H7ClF4NO]−、195 [C7H3ClF3O]−；hexaflumuron（459）：113、156、175、276、117；lufenuron（509）：175、326 [C9H4Cl2F6NO]−；novaluron（491）：113、156、141 [ClC6H4NO]−•、308 [C9H5ClF6NO2]−（以 85 [CF3O]− 替代 F5）；triflumuron（357）：154 [ClC6H3CONH]−、176 [C7H5F3NO]−。
- 正离子类特征（除 triflumuron 外）：141 [F2C6H3—C=O]+（2,6-二氟苯甲酰阳离子）；158 [C7H5F2NO+H]+（2,6-二氟苯甲酰胺）；化合物特有"质子化苯胺"（丢 2,6-二氟苯甲酰异氰酸酯 C8H3F2NO2）：teflubenzuron 198、flufenoxuron 306 [C13H8ClF4NO+H]+、fluazuron 323、lufenuron 328 [C9H5Cl2F6NO+H]+、chlorfluazuron 357；fluazuron/chlorfluazuron 另有环取代 N-芳基氨甲酰离子 348 [C13H6Cl2F3N2O2]+ / 383 [C13H5Cl3F3N2O2]+。
- triflumuron（359，N-2-氯苯甲酰型）：139 [ClC6H4—C=O]+；156 [ClC6H4—CONH2+H]+；178 [F3COC6H4NH2+H]+。

### 4.11.6 磺酰脲类除草剂（页 334-337）

#### 骨架特征
- 通式 R1NHCON'HSO2R2；两类：嘧啶基磺酰脲（多为 4,6-二甲氧基嘧啶-2-基）与三嗪基磺酰脲（多为 4-甲氧基-6-甲基-1,3,5-三嗪-2-基）。正离子 ESI（[M+H]+ 与 [M+Na]+）为主，负离子亦可。
- **类特征断裂（正离子）**：断脲 N—C（嘧啶/三嗪-2-胺侧）→ 两个 R1 端离子：质子化胺 [R1NH3]+（F1）与质子化异氰酸酯 [R1N=C=O+H]+（F2）；断磺酰脲 S—N → [R2SO2]+（F4）；断脲 C—N（苯磺酰侧）电荷留 R2 → [R2SO2NH2+H]+（F3）。

#### 4.11.6.1 嘧啶基磺酰脲（表 4.11.8a）
- 4,6-二甲氧基嘧啶型：F1 = 156 [C6H9N3O2+H]+（4,6-二甲氧基嘧啶-2-胺；**不总是出现**，有时出现 2-亚胺-4,6-二甲氧基-2,5-二氢嘧啶-5-基鎓 154 [C6H8N3O2]+）；F2 = 182 [C7H7N3O3+H]+（2-异氰酸基-4,6-二甲氧基嘧啶）；F4 = [M+H]−198；F3 = [M+H]−181。
- 甲酯类（halosulfuron-methyl、primisulfuron-methyl）丢 CH3OH；乙酯类（chlorimuron-ethyl、pyrazosulfuron-ethyl）丢 C2H5OH；foramsulfuron/nicosulfuron 丢 (CH3)2NH。
- 代表性数据：foramsulfuron（453）：156、182、272、255、408（−HN(CH3)2）；amidosulfuron（370）：154、182、261（−CH3SO2NHCH3）、218（261−HNCO）、124；chlorimuron-ethyl（415）：160、186、213、369（−C2H5OH）；nicosulfuron（411）：182、213、366（−HN(CH3)2）；oxasulfuron（407）：124、150、333（−C3H6O2）、284（−C6H9N3）、210；sulfometuron-methyl（365）：124、150、199；trifloxysulfuron（438）：156、182、257、331（重排丢 HNCO + SO2）。
- 负离子：amidosulfuron（368）：259（丢 CH3SO2NHCH3、电荷留嘧啶基）；nicosulfuron（409）：254 → −SO2 → 228 → 164；三嗪类 chlorsulfuron（356）：139 [C5H6N4O−H]−（脱质子 4-甲氧基-6-甲基三嗪-2-胺，正离子 141 的负离子对应物）。

#### 4.11.6.2 三嗪基磺酰脲（表 4.11.8b）
- F1 = 141 [C5H8N4O+H]+（4-甲氧基-6-甲基-1,3,5-三嗪-2-胺）；F2 = 167 [C6H6N4O2+H]+；F4 = [M+H]−183。
- chlorsulfuron（358）：141、167、175、111 [ClC6H4]+；cinosulfuron（414）：157、183、215、121 [C7H5O2]+；metsulfuron-methyl（382）：141、167、199、350（−CH3OH）；tribenuron-methyl（396）：155、181、199、364（−CH3OH）；triasulfuron（402）：141、167、219、359（−HNCO）；iodosulfuron-methyl（508）：141、167、325、476（−CH3OH）；thifensulfuron-methyl（388）：141、167、205；triflusulfuron-methyl（493）：264、461（−CH3OH）。
- 负离子（chlorsulfuron、metsulfuron-methyl、thifensulfuron-methyl、tribenuron-methyl）：主要类特征离子 = 脱质子 4-甲氧基-6-甲基-1,3,5-三嗪-2-胺 m/z 139。

### 4.11.7 氯化苯氧酸除草剂 CPA（页 337-339）

#### 骨架特征
- 负离子 ESI，[M−H]−。核心断裂：**芳基-脂肪醚键断裂、电荷保留在芳环（丢 oxiran-2-one C2H2O2），与 CO2 丢失竞争**；[M−H]− 亦丢 HCl；随后连续 −HCl、−CO。

#### 特征碎片/丢失（表 4.11.9）
| 化合物 | [M−H]− | 特征离子系列 |
|---|---|---|
| 2,4,5-T | 253 | 195 [Cl3C6H2O]−；159（−HCl）；123（−HCl）；95（−CO，[C5Cl]−） |
| 2,4-D | 219 | 161 [Cl2C6H3O]−（2,4-二氯苯氧基）；125（−HCl）；89（−HCl）；61（−CO，[C5H]−） |
| 4-氯苯氧乙酸 | 185 | 141（−CO2）；127 [ClC6H4O]−；91（−HCl） |
| dichlorprop | 233 | 161；125；89；61 |
| fenoprop | 267 | 195；159；123；95 |
| MCPA | 199 | 155（−CO2）；141 [ClCH3C6H3O]−；105（−HCl）；77（−CO，[C6H5]−） |
| MCPB | 227 | 141；105；77 |
| mecoprop | 213 | 141；105；77 |

- fluroxypyr（253）/triclopyr（254）：主碎片丢 C2H2O2 → 195/196；亦丢 HF 或 HCl。
- 芳氧基苯氧基丙酸酯类（正离子）：fluazifop-butyl（384.142）：丢丁烯 C4H8 → 328.079（游离酸）；丢 HCOOH → 282.074；**甲基重排 + 丢 CO → 254.079**（准确质量证明非 254.042 的乙烯丢失+醌结构）；238.047、164.032、119.049、91.054（tropylium）。clodinafop-propargyl（350）、quizalofop-ethyl（373）、haloxyfop-ethoxyethyl（434）、propaquizafop（444）同机理。fluazifop（328）：丢 HCOOH→282、丢丙-2-烯酸 C2H3COOH→256。
- 游离酸负离子：丢 3-甲基-oxiran-2-one C3H4O2：fluazifop（326）→254；续 −CO→226 [C11H7F3NO]−；108（•OC6H4O−）。

### 4.11.8 酚类化合物（页 339）

#### 骨架特征
- 酚类稳定苯氧基阴离子 → 负离子模式。

#### 特征碎片/丢失
| 化合物 | [M−H]− | 特征 |
|---|---|---|
| tetrachlorophenol | 229 | 193（−HCl）；165（−HCl、−CO） |
| 4-nitrophenol | 138 | 108（−•NO）；92（−•NO2） |
| 2,4-dinitrophenol | 183 | 153（−•NO）；137（−•NO2）；123（−2×•NO）；109（−•NO2、−CO）；95（−2×•NO、−CO） |
| chloroxynil | 186 | −HCl、−CO |
| bromoxynil | 274 | **Br− m/z 79 为主**；167（−Br•、−CO） |
| ioxynil | 370 | 243（−I•）；215（−I•、−CO）；**I− m/z 127** |
| bromofenoxim | 458 | 断肟 N—O 键 → 两个苯氧基阴离子，m/z 之和 = [M−1]−1：183 [C6H3N2O5]−（2,4-二硝基苯氧基）+ 274 [C7H2Br2NO]−（4-氰基-2,6-二溴苯氧基）；Br− 79；183 续 −•NO |

- 判定规则：**较重卤素（Br、I）倾向以自由基形式丢失**并产生卤素阴离子（Br− 79、I− 127）；Cl 则以 HCl 丢失为主。

### 4.11.9 其他除草剂（页 339-345）

#### 4.11.9.1 酰胺类
- isocarbamide（186）：130（丢 2-甲基丙烯 (CH3)2C=CH2）；57 [C4H9]+；87 [C3H6N2O+H]+。
- isoxaben（333）：165 [(CH3)O2C6H3—C=O]+（2,6-二甲氧基苯甲酰）；85 [C6H13]+；165 高能续：150（−CH3•）、122（−CO）、92（−H2C=O）。
- tebutam（234）：192 [C12H17NO+H]+（丢丙烯）；57 [(CH3)3C]+；91 tropylium；142 [C8H15NO+H]+（丢甲苯）。
- diphenamid（240）：167 [(C6H5)2CH]+（叔碳—羰基 C—C 直接断）；72 [(CH3)2N=C=O]+；134 [C9H12N]+（丢 CO + C6H6，二甲氨基重排至苯环）。

#### 4.11.9.2 苯胺类
- chloranocryl/dicryl（230）：69 [C3H5—C=O]+（2-甲基丙烯酰基）；202 [Cl2C6H3—N=C(CH3)2+H]+（挤出 CO）；174 [Cl2C6H3—N=CH2+H]+（丢丙烯醛 H2C=CHCHO）。
- flufenacet（364）：194 [C11H13FNO]+（丢 5-(三氟甲基)-1,3,4-噻二唑-2-醇）；124 [FC6H4—N=CH2+H]+（挤出 CO 重排）。
- mefenacet（299）：148 [C9H10NO]+（丢 1,3-苯并噻唑-2-醇）；120 [C8H10N]+（−CO 重排）；192 [C9H6NO2S]+（(1,3-苯并噻唑-2-氧基)乙酰阳离子，丢 N-甲基苯胺）。
- picolinafen（377）：359（−H2O）；357（−HF）；337（−2HF）；266 [C13H7F3NO2]+（丢 4-氟苯胺）；238 [C12H8F3NO+H]+（丢 FC6H4—N=C=O）；145 [CF3C6H4]+；95 [FC6H4]+。

#### 4.11.9.3 氯代乙酰苯胺类（表 4.11.10）
- 类特征断裂：**R3 烷基醚链以醇 ROH 丢失（F1）→ 再丢 2-氯乙烯酮 ClCH=C=O（F2）**；另 F1 −H2O、F2 −•CH3。CH3OH 丢失也是 APCI 中最丰离子。
- alachlor（270）：238（−CH3OH）；220（−H2O）；162 [C11H15N+H]+（−ClCH=C=O）；147 [C10H13N]+•；90 [ClCH=CHN=CH2+H]+。acetochlor（270）：224（−C2H5OH）；148；133。propachlor（212）：170（−C3H6）；152；94 [C6H5N2+H]+。dimethachlor（256）：224；148。metazachlor（278）：210（丢 1H-吡唑，替代 ROH）；134；105 [C8H9]+。metolachlor（284）：252；176；212（−C4H8O）；73 [C4H9O]+。propisochlor（284）：224；148。pretilachlor（312）：252；176；147（F2−•C2H5）；132。
- dimethenamid（276）：244（−CH3OH）；168（−ClCH=C=O）；73 [C4H9O]+（1-甲氧基丙-2-基碳正离子）。

#### 4.11.9.4 环己二酮肟类
- 类特征断裂：**肟取代基链以醇形式丢失 → 随后丢 CO 或丢环上取代基**；低碰撞能即广泛碎裂。
- cycloxydim（326）：280（−CH3CH2OH）；252（−CO）；180（丢 5,6-二氢-4H-噻喃 C5H8S）；101 [C5H9S]+。clethodim（360）：268/240/164；profoxydim（466）：280/238/180；sethoxydim（328）：282/254/178；tepraloxydim（342）：250/222/166。
- alloxydim（324）不同路线：先丢甲醇（甲酯）→292，随后 266、234、206、178、152、138、110、83；无烯丙醇丢失。

#### 4.11.9.5 二硝基苯胺类
- 类特征断裂：**N-取代基以烯烃丢失**——pendimethalin（282）丢 2-戊烯 C5H10；benfluralin（336）/butralin（296）丢丁烯 C4H8；fluchloralin（356）丢丙烯；trifluralin（336）、isopropalin（310）、nitralin（346）、oryzaline（347）丢 1-2 次丙烯。
- 后续：第一个烷基丢失后丢 H2O（邻位效应，需相邻 N-烷基的 H）和/或第二个烷基；benfluralin：280（−C4H8）→262（−H2O）；236/220（等效丢 CH3CHO）。

#### 4.11.9.6 咪唑啉酮类
- 正/负 ESI 均可。imazapyr（262）两条连续小分子丢失路径：路径 1：−CO→234→−NH3→217→−H2O→199 或 −CO2→173；路径 2：−C3H6→220→−H2O→202→−CO→174；另有 149 [C7H4N2O2+H]+（2-氰基吡啶-3-甲酸）、86 [C5H11N+H]+、69 [C5H9]+。imazethapyr 同序列。
- 注意：准确质量证明无 OE+• 碎片；imazamethabenz 中 m/z 177 曾被误判为脱羧产物（[C8H9N2]+ 计算值），实为仍含 COOH 的 [C9H9N2O2]+。

#### 4.11.9.7 硝基苯基醚类
- 负离子 ESI 首选（酸性化合物）。
- acifluorfen（360）：−CO2→316；−•NO→286；−HCl→250；−CO→222；195 [CF3C6H3ClO]−（2-氯-4-三氟甲基苯氧基，丢 C7H3NO4）；137 [C6H3NO3]−•（2-硝基苯-5-基氧化物）；107、79。
- aclonifen（263）：233（−•NO）；186（−•C6H5）；156（−•NO）；120（−HCl）。
- fomesafen（437）：316（丢甲磺酰异氰酸酯 CH3SO2—N=C=O）；286（−•NO）；195。

#### 4.11.9.8 苯达松与二硝基酚类
- bentazone（239，−）：197（−C3H6）；175（−SO2）；147（−CO）；133（−C3H6）；132（−•C3H7）。
- dinoseb/dinoterb（239，−，异构体丰度互补）：dinoseb：222（−•OH）；194（−•CH3、−•NO）；193（−•CH2CH3）；163（−•NO）；134 [C7H4NO2]−。dinoterb：224（−•CH3）；207（−•OH）；177（−•NO）；176（−HNO）；149 [C8H7NO2]−•（−CO）。

#### 4.11.9.9 尿嘧啶类
- bromacil（259）与 terbacil（215）：同一丢失序列——C4H8、HN=C=O、HN=C=O → 1-溴丙炔阴离子 [C3H2Br]− m/z 117 / 1-氯丙炔阴离子 [C3H2Cl]− m/z 73；bromacil 另有丰 Br− m/z 79。

#### 4.11.9.10 芳香酸类
- dicamba（219）：−CO2→175；−H2C=O→145 [Cl2C6H3]−。clopyralid（190）：−CO2→146。picloram（239）：−CO2→195；−HCl→159；−HCN→132 [C4Cl2N]−。

---

## Ch5 鉴定策略（页 351-370）

### 规则 1：化合物三分类（5.1，页 351-352）
- 类型：流程判据
- 内容：known knowns（→"确证身份"，如靶向筛选）；known unknowns（文献/数据库已记载、分析者起初未知，如大部分药物代谢物与杂质）；unknown unknowns / real unknowns（数据库中不存在）。
- 可编码性：直接可编码（可作检索逻辑分支）。

### 规则 2：确认 ≠ 鉴定（5.1，页 352）
- 类型：流程判据
- 内容：身份确认（confirmation）预设候选结构（与对照品同 RT/同碎片），不排除其他同特征化合物；鉴定（identification）不做任何先验假设，**必须排除所有其他可能结构**（De Zeeuw, 2004; Berendsen et al., 2013）。
- 可编码性：直接可编码（鉴定输出需带候选排除证据）。

### 规则 3：合成验证——质量测定即可（5.2，页 352-353）
- 类型：流程判据
- 内容：有机合成中间体/产物确认只需软电离分子量（open-access SQ LC–MS，正/负切换 ± 源内 CID）；不区分异构体、不能识别等质量副产物（除非 LC 分离）；HRAM 可确认元素组成。历史数据：约 70% 的结构确认仅凭 MS 即解决。
- 可编码性：直接可编码。

### 规则 4：EU 残留分析确证标准（2002/657 协议）（5.3，页 353-354）
- 类型：阈值 + 流程判据（数值化）
- 内容（需同时满足）：
  1. **保留时间：化合物洗脱时间应在分析标准品保留时间的 ±2% 以内**。
  2. **识别点（identification points）**：低分辨 MS 中 1 个诊断离子 = 1 点；TQ MS–MS 中 1 个诊断产物离子 = 1.5 点；**限残留量（MRL）化合物确证需 ≥3 点；禁用物质需 ≥4 点**。常规做法：2 个 SRM 通道（定量 + 定性），= 3 点。
  3. **离子比**：两个诊断离子之比应与标准品在规定的容差范围内一致。
- 诊断离子定义：相对丰度 > 标准品 10% 的任何化合物特异离子（分子离子、(脱)质子化分子、特征加合物、MS 或 MS–MS 碎片、甚至同位素峰）。
- 可编码性：直接可编码（RT ±2%、点数≥3/4、离子比容差、丰度>10% 均为数值判据）。

### 规则 5：SRM 产物离子选择——避开常见中性丢失（5.3，页 353）
- 类型：数值约束
- 内容：不要选由以下常见中性丢失产生的产物离子（结构特异性差）：**17（NH3）、18（H2O）、28（CO 或 C2H4）、32（CH3OH）、35（NH3+H2O）、44（CO2）、46（HCOOH）Da**。
- 可编码性：直接可编码（排除表）。

### 规则 6：SRM 通道数量与定量要求（5.3，页 354-355）
- 类型：数值约束
- 内容：1 个 SRM 通道/化合物通常不足；即使 2 个通道仍可能假阳性（Sauvage 2008; Berendsen 2013），需选高度结构特异性通道，必要时增加通道数。定量要求每色谱峰 **10–20 个数据点**；每个数据点 ≥2 个 SRM/化合物；驻留时间 <10 ms 不可接受 → 用 time-scheduled SRM 或 dynamic（scheduled）SRM（每化合物 30–60 s 窗口）。
- 可编码性：直接可编码（数据点下限 10、驻留时间下限 10 ms、窗口 30–60 s）。

### 规则 7：HRAM-MS 仪器适用性阈值（5.4，页 356）
- 类型：阈值
- 内容：适用于定量生物分析与残留分析的 HRAM-MS 仪器需同时满足：**分辨率 > 30,000；质量准确度 < 5 ppm；谱图采集速率 > 5 spectra/s；线性动态范围 ≥ 3 个数量级**（Ramanathan et al., 2011）。
- 可编码性：直接可编码（4 个并列数值判据）。

### 规则 8：HRAM-MS 确证与检索（5.4，页 356-357）
- 类型：流程判据
- 内容：HRAM 确证 = 保留时间 + 精确质量（确定元素组成）+（若可 MS–MS/MSn）产物离子精确质量；**前体离子 + 1 个产物离子的精确 m/z 匹配可显著减少假阴性**（Kaufmann et al., 2015）。数据可事后回溯检索（post-acquisition mining）。
- 可编码性：直接可编码。

### 规则 9：文库检索差异（5.5，页 357-359）
- 类型：流程判据
- 内容：EI（GC–MS）文库可达 70 万化合物（Wiley/NIST），LC–MS 文库仅数千；LC–MS 谱基于 EE+/EE−，与 OE+• 的 EI 谱裂解本质不同，不可混查；collision-cell CID（TQ/Q-TOF）与 ion-trap CID 谱仅部分共享特征；文库必须仪器厂商特异（或经 tune compound 校准）；碰撞能体系不同导致相对丰度差异。示例库：Broecker et al.（2011）：≈2500 化合物 × 3 碰撞能的产物离子谱 + ≈7500 化合物的分子式信息。
- 可编码性：需阈值（匹配算法参数）；谱型来源标注为必填元数据。

### 规则 10：天然产物去重复化（5.6，页 360-361）
- 类型：数值约束
- 内容：
  - **O-糖苷：糖苷键断裂 → 丢糖单元；C-糖苷：糖单元内跨环断裂 → 特征中性丢失 90、96、120、150 Da**（flavonoid 糖苷）。
  - 6-C- 与 8-C-糖苷异构体：负离子 MS–MS、离子阱 MS3 或源内 CID + MS–MS（pseudo-MS3）区分。
  - 数据分箱（bucketing）容差实例：**5 mDa 质量容差**（281 个 m/z–RT 桶，m/z 191.1421–1483.6699，RT 0.5–9.3 min）。
  - 甾体生物碱去重复：利用环丙烷环（cycloartenol 骨架）与 C10 羟基产生的关键碎片（Buxus 属，鉴定 14 个化合物）。
- 可编码性：直接可编码（90/96/120/150 Da 丢失表、5 mDa 桶宽）。

### 规则 11：代谢物质量位移表（5.7.1，表 5.1、5.2，页 362-363）
- 类型：数值约束（核心编码表）
- Phase I 位移（表 5.1）：
  | 反应 | Δ 标称 | Δ 单同位素 (Da) | Δ 质量亏损 (mDa) |
  |---|---|---|---|
  | 硝基还原 RNO2→RNH2 | −30 | −29.974 | +25.8 |
  | 2×去甲基/去乙基 | −28 | −28.031 | −31.3 |
  | 醇脱水 | −18 | −18.011 | −10.6 |
  | 氧化脱氯 RCl→ROH | −18 | −17.966 | +33.9 |
  | 硫脲→脲 | −16 | −15.977 | +22.8 |
  | 酯水解（甲酯） | −14 | −14.016 | −15.7 |
  | O/N/S-去甲基 | −14 | −14.016 | −15.7 |
  | 醇氧化为醛 | −2 | −2.016 | −15.7 |
  | C-羟化+脱水/去饱和 | −2 | −2.016 | −15.7 |
  | 氧化脱氟 RF→ROH | −2 | −1.996 | −4.3 |
  | 氧化脱氨基成酮 | −1 | −1.032 | −31.6 |
  | 氧化脱氨基成醇 | +1 | +0.984 | −16.0 |
  | 加氢（酮还原/π 加氢/开环） | +2 | +2.016 | +15.7 |
  | 醇氧化为羧酸 | +14 | +13.979 | −20.7 |
  | 单加氧（羟化/环氧化/N-氧化/N-羟化/S-氧化/醛氧化） | +16 | +15.995 | −5.1 |
  | 乙基→羧酸 | +16 | +15.959 | −41.5 |
  | 水合/内部水解 | +18 | +18.011 | +10.6 |
  | 双加氧（二羟化/硫醚→砜） | +32 | +31.990 | −10.2 |
  | 烯→二氢二醇 | +34 | +34.006 | +5.5 |
- Phase II 位移（表 5.2）：甲基化 +14.0157（+15.7）；羟化+甲基化 +30.0105（+10.5）；乙酰化 +42.0106（+10.6）；甘氨酸结合 +57.0215（+21.5）；**硫酸化 +79.9568（−43.2）**；羟化+硫酸化 +95.9517（−48.3）；牛磺酸 +107.0041（+4.1）；S-半胱氨酸 +119.0041（+4.1）；N-乙酰半胱氨酸 +161.0147（+14.7）；**葡萄糖醛酸化 +176.0321（+32.1）**；羟化+葡萄糖醛酸化 +192.0270（+27.0）；S-谷胱甘肽 +305.0682（+68.2）；去饱和+S-谷胱甘肽 +307.0838（+83.8）。
- 可编码性：直接可编码（两张位移/亏损表可作为代谢物搜索规则库）。

### 规则 12：Profile-group 定位法（5.7，页 362-363）
- 类型：流程判据
- 内容：把母药 MS–MS 谱解释透彻后，将结构划分为"profile groups"（对应特定碎片离子或中性丢失）；代谢物 m/z 位移与该组碎片离子的位移关联 → 定位生物转化发生的位置；互补离子越多越易划分（§3.5.2）。
- 可编码性：需阈值（需人工划分 profile group，但判定逻辑可编码）。

### 规则 13：PIA/NLA 筛选（5.7.1，页 363-365）
- 类型：数值约束
- 内容：TQ 前体离子分析（PIA）用特征碎片离子、中性丢失分析（NLA）用特征中性丢失筛选结构相关物。**Phase II 结合物：NLA 恒定丢失 80 Da（硫酸酯）或 176 Da（葡萄糖醛酸）**；谷胱甘肽结合物：NLA 丢 129 Da（焦谷氨酸）或 307 Da（谷胱甘肽）；PIA 用 m/z 130（质子化焦谷氨酸），或负离子 m/z 272（Dieckhaus 2005）；高分辨 MSE 后用 129.043 Da 精确丢失过滤。
- 可编码性：直接可编码。

### 规则 14：质量亏损过滤 MDF（5.7.1，页 365）
- 类型：阈值
- 内容：代谢 m/z 位移伴随质量亏损位移（去甲基 −0.0157 Da、羟化 −0.0051 Da）。**若无非 N/O-去烷基或大基团水解：Phase I 代谢物质量亏损位移限 ±40 mDa；Phase II 限 ±70 mDa**（在母药精确 m/z 的窗口内过滤）。发生大结构改变（如 N-去烷基）时必须追加额外过滤器（Zhu et al., 2006）。
- 可编码性：直接可编码（±40/±70 mDa 双窗口阈值）。

### 规则 15：H/D 交换区分氧化类型（5.7.1，页 365）
- 类型：流程判据（阈值式结论）
- 内容：羟化、N-氧化/硫氧化/环氧化三者的 m/z 位移**均为 +15.9949 Da**，不可由质量区分。D2O 流动相 H/D 交换：**羟化代谢物发生交换（−OH、−COOH、−NH 上 H 换 D），环氧化与 N-/S-氧化产物不交换** → 可区分 C-羟化 vs N-/S-氧化/环氧化。
- 可编码性：直接可编码（D2O 重分析实验分支）。

### 规则 16：代谢物鉴定工作流（5.7.1，页 362、364）
- 类型：流程判据
- 内容：四步：① 样品前处理 + 宽范围通用梯度 LC（必要时 HILIC）；② 母药 MS–MS/MSn 谱彻底解释；③ DDA/DIA（HRAM 优先）筛选；④ 数据解释 + 确认实验。迭代策略：(1) 识别母药谱中特征产物离子；(2) 对样品与空白生成 XIC 筛查；(3) 仔细检查产物谱。**无 NMR 时一般无法区分位置异构体**。
- 可编码性：直接可编码（流程步骤可脚本化）。

### 规则 17：杂质/降解产物鉴定（5.7.2，页 366-367）
- 类型：流程判据
- 内容：同 profile-group 法。trimethoprim 实例：[M+H]+ 291 的特征碎片 m/z 123（profile group A，2,4-二氨基嘧啶-5-基甲基）与 m/z 181（profile group B，3,4,5-三甲氧基苄基）。(a) +14 Da 副产物（305）：m/z 123 仍在、181 变成 195 → 变化在 group B；275/230 存在、244 消失 → 一个甲氧基被乙氧基取代。(b) +48 Da 副产物（339）：MS 谱中**单溴同位素图案**（M:M+2 ≈ 1:1）→ 甲氧基被 Br 取代；group B 碎片 123/229（后者带单溴图案）→ 变化在 group B；NMR 定位置。
- 判断要点：**m/z 位移 + 同位素图案（Cl ≈3:1、Br ≈1:1 的 M+2 峰）→ 元素替换结论**；异构体（如 MDMA 的 N,N-二甲基 vs N-乙基异构体）：同碎片集合、不同相对丰度 + 不同 RT → 需合成标准品验证。
- 可编码性：直接可编码（位移→反应/替换映射 + 同位素图案判据）。

### 规则 18：已知未知物鉴定流程（5.8，页 366-369）
- 类型：流程判据
- 内容：① 收集信息（样品来源、溶剂、化学背景）；② 检验 MS 可分析性（EI GC–MS + 正/负 ESI LC–MS，可加 MALDI/DESI）；③ 尽早用 HRAM-MS 定元素组成；④ 数据库检索（**注意：MS 给单同位素质量，数据库多为平均分子量——[M+H]+ 检索前必须减质子**；离子阱 vs 碰撞池谱不可互查）；⑤ 用观察到的碎片/预测碎片（Mass Frontier、MetFrag、SIRIUS 等）过滤检索命中的结构；⑥ 购买/合成标准品核对 RT、UV、碎片；NMR/IR 定立体化学。
- 可编码性：直接可编码（步骤化 + 减质子预处理 + 碎片一致性过滤）。

### 规则 19：元素组成计算约束示例（5.8，页 369）
- 类型：数值约束
- 内容：实例（[M+H]+ m/z 212.120）：约束 = EE+、**容差 10 mDa**、C 0–20、H 0–40、N 0–6、O 0–6、RDBE ≥ 3.5、N 为奇数 → 两个候选：[C13H14N3]+（RDBE 8.5，+1.4 mDa）与 [C8H14N5O2]+（RDBE 4.5，+5.4 mDa）；结合碎片（MSn：195 = −NH3；94+119 互补 = [M+H]+1；94 含奇数 N、119 含 0/偶数 N 的氮规则）选前者。
- 可编码性：直接可编码（约束集即参数）。

### 规则 20：MSn 碎片树判据（5.8，页 369，1,3-二苯胍实例）
- 类型：流程判据
- 内容：m/z 212 → MS2：195（−NH3）、94、119（互补对，和 = [M+H]+1）；MS3：94→77（[C6H5]+ 苯基阳离子，−NH3）、119→92（−HCN）、119→77（−HN=C=NH）。UV 236 nm → 单取代芳环。小碎片树 → 亚结构 → 拼结构 → 数据库（ChemSpider ≈400 异构体）→ 预测碎片过滤（Sigma-Aldrich 5 个候选，Mass Frontier 预测）→ 标准品确认。
- 可编码性：需阈值（碎片树匹配算法）。

### 规则 21：真未知物（real unknown）与结论表述（5.8，页 369-370）
- 类型：流程判据
- 内容：流程同规则 18；数据库检索无结果即意识到是"真未知"；必须用亚结构拼装 + NMR/IR；**仅凭 MS 不能解决**。结论置信度表述三要素：元素组成与完整分子精确质量一致；主要碎片可归属且与结构一致；无异常。尽量给出多个候选结构而非单一结构。
- 可编码性：直接可编码（结论模板 + 置信度枚举）。

---

## 附：跨章节通用数值速查

| 数值 | 内容 | 出处 |
|---|---|---|
| 68 Da | 咪唑丢失 C3H4N2 | 4.9.1（页 289） |
| 69 Da | 三唑丢失 C2H3N3 | 4.9.2（页 290） |
| m/z 125 / 159 | 单/二氯苄基阳离子 | 4.9.1-2（页 289-291）、4.10.4、4.11.5.2 |
| 57 Da | CH3N=C=O（N-甲基氨基甲酸酯类丢失）；[C4H9]+ | 4.11.2.1（页 319）；4.9.2、4.11.9 |
| 32/28/27 Da | CH3OH/CO/HCN 级联（苯并咪唑） | 4.9.3（页 292）、4.10.1.1（页 297） |
| 14.016 Da | a/b 同系物（阿维菌素）；去甲基 | 4.10.1.2（页 297）；表 5.1（页 363） |
| m/z 152 | 质子化鸟嘌呤（抗病毒药共有） | 4.10.3.4（页 308） |
| ±2% RT、3/4 识别点、1 vs 1.5 点、10% 诊断离子丰度 | EU 2002/657 确证标准 | 5.3（页 353-354） |
| 17/18/28/32/35/44/46 Da | SRM 避免的常见丢失 | 5.3（页 353） |
| 分辨率 >30,000；<5 ppm；>5 spectra/s；≥10³ 动态范围 | HRAM 仪器判据 | 5.4（页 356） |
| 90/96/120/150 Da | C-糖苷跨环丢失 | 5.6（页 360） |
| ±40 / ±70 mDa | MDF 窗口（Phase I / II） | 5.7.1（页 365） |
| 80 / 176 Da；129 / 307 Da | NLA：硫酸/葡萄糖醛酸；谷胱甘肽/焦谷氨酸 | 5.7.1（页 363-365） |
| 10 mDa；C 0-20、H 0-40、N 0-6、O 0-6；RDBE≥3.5 | 元素组成计算约束实例 | 5.8（页 369） |
