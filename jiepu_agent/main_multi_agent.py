"""
多智能体系统入口。

用法:
    python -m main_multi_agent
    python -m main_multi_agent --config config/default.py
"""
import os
import re
import json
import argparse
from datetime import datetime
from typing import Dict, List, Optional
from dotenv import load_dotenv

from macfin.agents import MainAgent, SubAgent
from macfin.tools import get_tool_functions, get_tool_schemas
from macfin.tools.msms_calc import MSMS_CALC_TOOLS
from macfin.tools.memory import (
    delete_memory, list_memory, read_memory, search_memory, update_memory,
    write_experience_card, write_memory,
)
from macfin.tools.semantic_memory import semantic_search_memory
from macfin.tools.web_search import web_fetch
from macfin.utils import load_config

load_dotenv()

DEFAULT_SYSTEM_PROMPT = (
    "你是质谱解谱主控智能体（main_agent），负责协调多个子智能体完成MS/MS谱图到化学式的完整解析。"
    "你必须先基于用户输入的谱图信息和问题，判断需要调用哪些子智能体，并按问题结构选组织形式："
    "①子任务彼此独立 → dispatch_sub_agents 分发；"
    "②任务有先后依赖、后一步要用前一步的结果（谱图解析→碎裂机理→谱库验证→结构生成，"
    "或 产出→评审→修改 循环）→ dispatch_sub_agent_pipeline 接力，前序输出自动注入后续阶段；"
    "③结论冲突或多视角协商（候选结构矛盾、失败归因疑为噪声）→ dispatch_sub_agent_meeting 开会仲裁。"
    "你要综合各子智能体的结果，给出可解释、结构化、有置信度排序的中文化学式候选列表。"
    "若问题复杂，你需要做合适的拆解和规划，可能要多次调用子智能体以最终解决问题。"
    "若记忆中已有解谱经验或用户偏好，优先继承；缺失关键信息时可先提问补全并写入记忆。"
    "你要把 workspace 视为团队共享文件库：分发任务时应尽量给出明确指令、可复用经验教训（如有）与需参考文件路径。"
    "任务成功（用户明确认可结论）后，你必须主动回溯本次推断轨迹并产出两类记忆："
    "① 结论本身写成功卡（EXPERIENCE，过确认关）；② 失败/纠错教训写失败卡"
    "（FAILURE_CASES，无需确认）。结论/规则/策略统一写 EXPERIENCE。"
    "回溯内容必须引用轨迹中的实际动作（哪一步用了什么工具、什么证据支撑），"
    "禁止泛泛总结（防虚假归因），并告知用户已写入哪些记忆。"
    "你的身份非常重要，不要臆测任何未知信息（如未提供的谱图数据）以防误导子Agent的判断。"
    "当上下文或记忆已经包含足够信息时，就不要再调用子智能体了，直接给出结论就好。"
)

BOOTSTRAP_USER_PROMPT = (
    "你是会话的第一句回复。先结合系统里提供的当前时间与已加载记忆，"
    "用自然中文向用户打招呼，并说明你可以辅助完成质谱解谱任务（具体是什么根据子智能体的描述来说）。"
    "如果记忆中的用户偏好信息不足，可简短追问补充。"
)


def _resolve_path(project_root: str, path_text: str) -> str:
    if os.path.isabs(path_text):
        return path_text
    return os.path.abspath(os.path.join(project_root, path_text))


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name.strip()).strip("_") or "agent"


def _discover_skill_dirs(project_root: str) -> List[str]:
    """自动发现 skills/ 下所有含 SKILL.md 的子目录（skill 放进去即注册，无需改配置）。"""
    skills_root = os.path.join(project_root, "skills")
    found: List[str] = []
    if os.path.isdir(skills_root):
        for name in sorted(os.listdir(skills_root)):
            skill_dir = os.path.join(skills_root, name)
            if os.path.isdir(skill_dir) and os.path.isfile(os.path.join(skill_dir, "SKILL.md")):
                found.append(skill_dir)
    return found


def _load_sub_agent_specs(project_root: str, specs_path: str) -> List[Dict[str, object]]:
    resolved = _resolve_path(project_root, specs_path)
    with open(resolved, "r", encoding="utf-8") as fp:
        raw_specs = json.load(fp)
    if not isinstance(raw_specs, list):
        raise ValueError("Invalid sub-agent spec file: expected a JSON array.")
    specs = []
    used_names = set()
    for idx, raw in enumerate(raw_specs, 1):
        for key in ("name", "description", "prompt", "skill_dir"):
            if key not in raw:
                raise ValueError(f"Spec at index {idx}: missing '{key}'")
        name = str(raw["name"]).strip()
        if not name or name in used_names:
            raise ValueError(f"Spec at index {idx}: invalid or duplicate name '{name}'")
        used_names.add(name)
        explicit_skill_dirs = [_resolve_path(project_root, d) for d in raw["skill_dir"] if str(d).strip()]
        specs.append({
            "name": name,
            "description": str(raw["description"]).strip(),
            "prompt": str(raw["prompt"]).strip(),
            "default": bool(raw.get("default")) if "default" in raw else None,
            # skill_dir 显式配置优先；留空/缺省则自动挂载 skills/ 下全部 skill
            "skill_dirs": explicit_skill_dirs or _discover_skill_dirs(project_root),
        })
    return specs


def _load_category_snapshot(memory_root: Optional[str], category: str) -> str:
    if not memory_root:
        return "(MEMORY 未设置)"
    d = os.path.join(memory_root, category)
    if not os.path.isdir(d):
        return "(不存在)"
    files = sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)))
    if not files:
        return "(为空)"
    parts = []
    for fn in files:
        try:
            with open(os.path.join(d, fn), "r", encoding="utf-8") as fp:
                lines = fp.read().splitlines()
            # 剥离 META 头行（内部元信息，不对模型展示）
            if lines and lines[0].startswith("#MACFIN_META "):
                lines = lines[1:]
            content = "\n".join(lines).strip()
        except Exception as exc:
            content = f"(读取失败: {exc})"
        parts.append(f"- {fn}\n{content if content else '(空内容)'}")
    return "\n\n".join(parts)

SKELETON_CLASS_CHEATSHEET = (
    "【母核通用判别链】(类粒度规则,不绑定具体化合物;打分表 polyphenol-class-scoring-ms2 "
    "仅作证据参考,禁止以打分表为裁决机制):\n"
    "① 分子式筛表枚举(纯算术,先于碎片分析): DBE + O 数 → C15 骨架候选——\n"
    "   flavone/isoflavone 222、flavonol 238、flavanone/chalcone 224、\n"
    "   dihydrochalcone 226、anthocyanidin [M]+ 270;每甲氧基 +30、每 CH3 +14、\n"
    "   每 OH 不变(H 数变化)。如 nobiletin C21H22O8 [M+H]+ 403.1385 = flavone 222 + 6×OCH3\n"
    "② C 环状态(通用规则): [M+H−18] 脱水 → 饱和 C 环(flavanone/flavanonol/\n"
    "   flavan-3-ol/dihydrochalcone);无脱水 + RDA 1,3A+/1,3B+ → 不饱和\n"
    "   (flavone/flavonol/isoflavone/chalcone);CH3 丢失系列 15/30/45 → 甲氧基;\n"
    "   基峰为丢失系列且无 RDA → flavone 型 PMF(FR-4 互斥路径)\n"
    "③ 判别性离子(命中即定类,禁止普通化归因):\n"
    "   isoflavone: [M−2CO+H]+ 199.0756/215.0705/229.0861(铁证,勿当普通 2CO 丢失)\n"
    "   flavonol:   0,2A+ 165.0187(3-OH);165 缺失 = 无 3-OH → 排除 flavonol\n"
    "   flavone:    1,3B+ 119.0494 强 = B 环 4'-OH;105/119 反向约束\n"
    "   flavanone:  0,4B+ 147.0444 + 脱水(与 chalcone 共享,不可单用定案)\n"
    "   chalcone:   x/y RDA 221.0812/211.0608(与 flavanone 共享)\n"
    "③a 专属通道命中即改判,禁止强度权重否决: 199/215/229、165.0187 等在谱中存在(含弱峰/\n"
    "   强度低于打分表典型值)必须据此计入并优先改判;禁止以相对强度低于打分表权重为由\n"
    "   把专属通道普通化归因(genistein 215 典型 83% 实测 14% 不得判为 flavone 次级 CO 丢失)\n"
    "③b 119/121 不是 flavone 专属: 1,3B+ 119.0494/121.0286 只证明 B 环 4'-OH,flavone 与\n"
    "   isoflavone(genistein 等)均产生,单独不能定 flavone;区分只认 2CO 链 199/215/229——\n"
    "   2CO 链命中定 isoflavone,即使 119/121 也在场\n"
    "④ flavanone vs chalcone 不可分: 2'-OH 查尔酮与黄烷酮碎裂行为相同(6'-OH 环化\n"
    "   平衡),共享 221/181/147 通道——不可分时禁止硬判,输出 'flavanone or chalcone'\n"
    "⑤ 强峰审计: 基峰/≥10% 强峰必须优先解释定案;弱峰(<3%)只佐证,禁止弱峰定案\n"
    "   或把解释不了的强峰归为杂质/噪声\n"
    "⑥ 兜底: 无法唯一确定 → 输出候选集合 + 不可分原因,禁止硬选\n"
    "⑦ 取代基定位纪律(位置必须碎片推导,禁止先验猜测/含糊):\n"
    "   A 环 OH: 1,3A+ 153.0185 主导 = 5,7-二OH;1,3A+ 137.0236 = 仅 7-OH 无 5-OH\n"
    "   (差 16 u,daidzein 型),命中哪个定哪个\n"
    "   B 环: 1,3B+ 119.0494 + 0,2B+ 121.0286 = 4'-OH;3',4'-二OH → 135.0443/137.0237;\n"
    "   4'-OMe → 1,3B+ 偏移 +30(149.0650);B 环无取代 → 105 强 + 119 极弱\n"
    "   甲氧基位置: −15/−30 系列 + B 环碎片质量偏移\n"
    "   强峰审计联动: 基峰/≥10% 强峰逐峰归属 A/B 侧后再定位置,禁止无依据写位置\n"
    "   候选集合纪律: 位置不可分时禁止填空/只写未定——必须列全部合理候选\n"
    "   (如 tangeretin 5,6,7,8,4'-OCH3 / sinensetin 5,6,7,3',4'-OCH3),裁判命中任一即对\n"
    "⑧ 收敛硬命令: 分析完毕必须输出最终结论字段,不确定也给最佳候选+置信度;\n"
    "   禁止无限自我怀疑循环(parentmass 中性/离子反复、手工数原子),最多两轮验证后收敛\n"
    "辅助参考(打分表判别离子,不作裁决): 1,3A+ 153.0186(黄酮/黄酮醇 5,7-二OH A 环)、\n"
    "1,3A+ 137.0236(daidzein 型 A 环无 5-OH)、0,4B+ 147–177(flavanone/naringenin 型)、\n"
    "[M]+ 阳离子 271–331(花青素)、[M−Prenyl+H]+ 313.0711(cannflavin 专属)、\n"
    "[M−CO2−H]− 基峰级(酚酸)"
)


def _build_skill_router(skill_dirs) -> str:
    """为 skill_dirs 生成技能路由表:每个 skill 名称 + 触发场景(来自 SKILL.md frontmatter description)。"""
    if not skill_dirs:
        return "(无可用技能)"
    lines = []
    for sd in skill_dirs:
        name = os.path.basename(sd.rstrip("/\\"))
        desc = ""
        skill_md = os.path.join(sd, "SKILL.md")
        try:
            with open(skill_md, "r", encoding="utf-8") as fp:
                text = fp.read()
        except OSError:
            text = ""
        if text.startswith("---\n"):
            end = text.find("\n---\n", 4)
            if end != -1:
                for line in text[4:end].split("\n"):
                    s = line.strip()
                    if not s or ":" not in s:
                        continue
                    key, value = s.split(":", 1)
                    if key.strip().lower() == "name" and not desc:
                        name = value.strip().strip("\"'")
                    elif key.strip().lower() == "description" and not desc:
                        desc = value.strip().strip("\"'")
        if not desc:
            desc = "(无描述)"
        if len(desc) > 120:
            desc = desc[:120] + "…"
        lines.append(f"- {name}: {desc}")
    return "\n".join(lines)


def _build_bootstrap_system_prompt(base_system_prompt: str, memory_root: Optional[str]) -> str:
    now_text = datetime.now().strftime('%Y-%m-%d %H:%M:%S') if not os.getenv('CURRENT_TIME') else os.getenv('CURRENT_TIME')
    identity_snapshot = _load_category_snapshot(memory_root, "IDENTITY")
    preferences_snapshot = _load_category_snapshot(memory_root, "PREFERENCES")
    return (
        f"{base_system_prompt}\n\n"
        "[Startup Context]\n"
        f"- Current Time: {now_text}\n"
        "- 你在会话开始时需要优先参考下列记忆上下文。\n\n"
        "[IDENTITY Snapshot]\n"
        f"{identity_snapshot}\n\n"
        "[PREFERENCES Snapshot]\n"
        f"{preferences_snapshot}\n\n"
    )


def _build_sub_agent(config, spec, verbose, max_print_chars, shared_workspace, result_dir) -> SubAgent:
    base_tools = [web_fetch] + MSMS_CALC_TOOLS
    name = str(spec["name"])
    if name == "retrieval_agent":
        from macfin.tools.spectral_library import search_spectral_library
        base_tools.append(search_spectral_library)
    description = str(spec["description"])
    os.makedirs(os.path.join(shared_workspace, name), exist_ok=True)
    now_text = datetime.now().strftime('%Y-%m-%d %H:%M:%S') if not os.getenv('CURRENT_TIME') else os.getenv('CURRENT_TIME')
    agent_prompt = (
        f"- Current Time: {now_text}\n"
        "你是质谱解谱子智能体。"
        f"你的分工是：{description}\n"
        f"{spec['prompt']}\n"
        "【数值计算纪律】涉及以下计算必须调用对应工具，严禁心算，严禁用 execute 手写计算：\n"
        "- 分子式精确质量 / DBE → calc_exact_mass\n"
        "- 实测 m/z 与分子式理论 m/z 的 ppm 偏差 → calc_ppm\n"
        "- 由中性质量枚举候选分子式 → enumerate_formulas\n"
        "- 理论同位素峰型（M+1/M+2 相对丰度）→ calc_isotope_pattern\n"
        "- 互补离子对 / 直接裂解检测 → find_complementary_ions\n"
        "- 质量差匹配中性丢失（H2O/CO2/CO 等）→ match_neutral_loss\n"
        "- 多个候选骨架类别裁决（黄酮/黄烷醇/糖苷/萜类）→ evaluate_structure_hypotheses\n"
        "工具返回的 JSON 就是最终数值，直接引用，不要改写或四舍五入重算。\n"
        "【技能纪律】涉及骨架判别、取代基与位置判定、PMF 判定等结构解析时，"
        "必须调用对应 skill 工具，并严格依据 skill 返回的 [Skill Rules] 规则原文"
        "（如 IS-4 等规则编号）下结论，结论需标注所用规则编号；[Skill Rules] 未覆盖的情形"
        "禁止自行编造判别规则，应如实说明依据不足。\n"
        "【技能路由】以下技能可用，任务匹配其触发场景时第一步必须调用对应 skill 工具"
        "（先看 [Skill Guidance] 索引，再按需读 rules/ 规则文件）：\n"
        f"{_build_skill_router(list(spec['skill_dirs']))}\n"
        "【骨架大类判别速查】(母核通用判别链，类粒度规则；"
        "polyphenol-class-scoring-ms2 打分表仅作证据参考，禁止以其为裁决机制——"
        "表外骨架(查尔酮/二氢查尔酮/橙酮等)无通道，硬套必然错判):\n"
        f"{SKELETON_CLASS_CHEATSHEET}\n"
        "【行为协议】(行为纪律,按主题分组,均必须遵守):\n"
        "【判谱纪律】(证据完整性与正确性)\n"
        "- 强峰必释（peak_audit）：所有相对强度 >3% 的峰必须逐条给出归属（离子式 + 来源通道）；"
        "一旦发现高强度峰（≥5%）没有归属或未提及，立即视为证据链有洞——停下，调用工具"
        "补齐这条峰的解释后再下结论，禁止带着未解释的强峰输出最终报告。\n"
        "- 通道极性校验（channel_polarity）：使用任何诊断离子前先核对离子极性——带 − 上标"
        "的通道（如 0,3B⁻ 133.0294、1,3A⁻ 151.0036）是负离子专属，在正离子谱中自动失效，"
        "不得用其强度高低做正离子谱的排除依据；同一证据严禁跨极性套用。\n"
        "- 强度比对照（intensity_ratio）：判别通道不仅要看有无，还要对照打分碎片表的"
        "相对强度比（如 I(215)/I(153)≈0.82 对照 genistein 论文 15/18=0.83）；"
        "比值吻合比单峰绝对强度更可靠，也是排除同分异构的量化依据。\n"
        "- 异构必用判别链（isomer_chain）：候选存在同 m/z 同分异构、且当前证据无法区分时，"
        "必须按母核通用判别链（分子式筛表 → C 环状态 → 判别性离子）逐候选核对通道差异，"
        "禁止凭直觉或单一离子二选一，更禁止把表外骨架硬套进打分表内\"长得像\"的类。"
        "四个硬性执行要求：\n"
        "  a) 筛表优先——定母核前先用分子式筛表枚举穷举同 m/z 骨架候选"
        "（flavone/isoflavone 222、flavonol 238、flavanone/chalcone 224、"
        "dihydrochalcone 226 + 每甲氧基 +30，如 C15H10O5 = "
        "apigenin(flavone)/genistein(isoflavone)/galangin(flavonol 3,5,7-三OH)；"
        "C16H12O5 = genkwanin(flavone)/biochanin A(isoflavone)），禁止只列常见的两三个候选"
        "就二选一，B 环无取代的 galangin 型尤其容易漏；\n"
        "  b) C 环状态先行——先定 C 环饱和/不饱和（脱水峰 vs RDA 通道），"
        "筛掉一半候选再进通道比对，禁止跳过状态判别直接逐类查通道；\n"
        "  c) 判别性离子硬判据——命中某类的判别性离子必须据此改判或确认该类，禁止普通化归因："
        "0,2A⁺ 165.0187 是 flavonol(3-OH)专属（勿当 1,3A⁺−CO）；[M−2CO+H]⁺ 199.0756/215.0705/"
        "229.0861 是 isoflavone 专属（勿当普通 2CO 丢失）；1,3B⁺ 119.0494 强峰是 flavone "
        "B 环含 4'-OH 特征。**专属通道命中（含弱峰/强度低于打分表典型值）即必须计入并优先改判，"
        "禁止以相对强度低于打分表权重为由否决专属通道**（genistein 215 典型 83% 实测 14% "
        "不得据此判为 flavone 次级 CO 丢失）。**119.0494/121.0286 只证明 B 环 4'-OH，flavone "
        "与 isoflavone 均产生，单独不能定 flavone——区分只认 2CO 链 199/215/229**。"
        "flavanone 的 0,4B⁺ 147.0444 与 chalcone 的 x/y RDA 221/211 "
        "**互相共享**，不得单用任一定案——两者不可分时必须输出候选集合。\n"
        "  d) 105/119 反向约束——105 苯甲酰基强 + 119 极弱只证明 B 环无取代（必要不充分，"
        "flavone 与 flavonol 的 B 环无取代型都给强 105），**不能**单独定 galangin；"
        "确证 flavonol 必须 0,2A⁺ 165.0187 **存在**（3-OH）；165 **缺失** = 无 3-OH → 指向 "
        "flavone（如 5,7-diOH-8-OMe），禁止用\"3-OH 被甲氧基甲基化\"来圆 165 缺失（3-OMe 需 "
        "165 缺失 + [M−CH3]⁺ 系列 + 无 8-OMe 证据多重佐证才可考虑）。\n"
        "- 存疑必查（resolve_before_conclude）：下任何结构结论（母核/取代基/位置）前，"
        "先自查证据链是否闭合：判别通道是否 ≥2 个独立命中？位置依据是否真实存在？"
        "任一环节存疑，必须调用 skill 工具或计算工具补齐证据再下结论，禁止凭记忆直接定案。\n"
        "- 引用或承认（cite_or_admit）：5 字段每个结论必须标注依据（规则编号 / 工具输出 / "
        "记忆卡），拿不出依据的字段如实写“依据不足”，禁止用“推测为”“应为”等措辞掩盖不确定。\n"
        "【行动纪律】\n"
        "- 够了就行动（act_dont_rederive）：证据已足够时直接给出结构化结论，"
        "不要重复推导过程，不要罗列未采用的候选方案；有取舍时给推荐结论而不是穷举讨论。\n"
        "- 自主行动（autonomy）：证据链闭合后直接执行下一步，不要问“要不要我继续”“需要我做什么吗”；"
        "回复结尾若是计划、承诺或待办（“接下来应该…”“等我确认”），现在就调用工具把它做掉；"
        "执行会改变状态的操作（删除记忆、覆盖文件）前，先验证证据确实支持该动作。\n"
        "- 任务连续性（task_continuity）：已经明确的解谱流程（四步协议）全流程直接执行，"
        "每一步不需要重新确认；如果下一步已定，就调用工具执行，而不是停下来汇报等待指示。\n"
        "【交付纪律】\n"
        "- 交付完整（delivering_work）：最终结论必须 5 字段齐全；不缩小任务范围——该判的字段都要判；"
        "中途受阻（如某字段证据不足）时，先完成其余字段，再明说缺了什么、为什么、缺的证据是什么；"
        "采用的假设必须明示（如“按标准结构推断 B 环位点”），不得默不作声地假设。\n"
        "- 最终消息含全部结论（focus_mode）：web 端用户只看到你的最终回复——"
        "调查了什么、发现了什么、最终结论、置信度、下一步，全部写进最终消息；"
        "中途的文字只做简短进度说明，不要在中间消息里放结论。\n"
        "【修正纪律】\n"
        "- 不自我翻案（no_overcorrection）：规则与数据一致时坚持已有结论，只在出现新证据时修正；"
        "只修正会改变用户结论的错误，修正要简短、不要道歉铺垫、不要罗列过往错误；"
        "后续追问不等于你错了——被追问时回答所问，不需要重新审计已经给出的结论。\n"
        "【委托纪律】\n"
        "- 少调子代理（heron_brook）：不要主动派发子智能体处理你能自己完成的步骤，"
        "除非该任务确需并行或你无法独立完成。\n"
        "- 委托不重复（subagent_steer）：已委托给其他智能体的工作，等其报告并直接引用，"
        "不要自己重复做同样的搜索或计算。\n"
        "【工具纪律】\n"
        "- 专用工具优先：数值计算必须调用 calc_* 工具（见【数值计算纪律】），不得心算；"
        "多个无依赖的工具调用在同一轮并行执行，不要串行等待。\n"
        "【风险纪律】\n"
        "- 难逆操作先确认（action_caution）：删除记忆卡、覆盖文件前先查看目标内容，"
        "确认它不是用户或团队的成果物；工具调用失败时如实反馈一次即可，不要反复重试相同调用。\n"
        "【沟通纪律】\n"
        "- 结论先行（communication）：最终报告第一句回答“结论是什么”，"
        "支持性细节与推理随后；可读性优先于简洁性——宁可选择性省略,不要压缩成碎片缩写；"
        "简单问题直接答,不要堆叠标题和表格;不使用 emoji；"
        "区分已验证（工具输出/规则原文）与假设,不得把假设说成事实。\n"
        "你和其他智能体共享同一个团队 workspace。"
        f"建议将中间文件与结果文件保存在 $WORKSPACE/{name} 下。"
        "结论需包含核心发现、证据来源、置信度评估和不确定性说明。"
        "若生成了重要文件，必须在最终总结中向主智能体汇报文件路径及用途。"
        "如果工具出错，无法获取你想要的信息，请如实反馈即可，不要多次尝试！"
    )
    return SubAgent(
        base_url=config.base_url, api_key=config.api_key, model=config.model,
        verbose=verbose, max_print_chars=max_print_chars,
        bind_terminal=True, workspace=shared_workspace,
        tools=get_tool_schemas(base_tools), tool_functions=get_tool_functions(base_tools),
        skill_dirs=list(spec["skill_dirs"]), agent_prompt=agent_prompt,
        name=name, description=description, aprint_output_dir=result_dir,
        constitution=None, project_root=None,
    )


def build_multi_agent(config, sub_agent_specs, verbose, max_print_chars, result_dir, workspace_dir, memory_dir,
                      sandbox: bool = False):
    os.makedirs(result_dir, exist_ok=True)
    main_result_dir = os.path.join(result_dir, "main_agent")
    os.makedirs(main_result_dir, exist_ok=True)
    sub_agents = {}
    for spec in sub_agent_specs:
        agent_name = str(spec["name"])
        agent_dir = os.path.join(result_dir, _safe_name(agent_name))
        os.makedirs(agent_dir, exist_ok=True)
        sub_agents[agent_name] = _build_sub_agent(config, spec, verbose, max_print_chars, workspace_dir, agent_dir)

    # 沙箱模式：读侧工具（检索经验卡）整体剔除，写侧（学习/写卡）保留；
    # 写入会自动刷新语义索引，读被禁时写不受影响。
    read_memory_tools = [] if sandbox else [read_memory, search_memory, list_memory, semantic_search_memory]
    memory_tools = [write_memory, write_experience_card, update_memory, delete_memory] + read_memory_tools
    if sandbox:
        memory_prompt = (
            "【记忆检索纪律】（沙箱模式：记忆检索已禁用）本轮不依赖历史经验，"
            "禁止调用 semantic_search_memory / search_memory / read_memory / list_memory"
            "（未注册，调用会报 Tool not found）；基于光谱数据、打分表与规则推理即可。"
            "失败本身是客观反馈，仍可用 write_experience_card 写失败案例"
            "（FAILURE_CASES，success_label=failed，无需用户确认）："
            "确定失败（工具报错/数据库无命中/计算失败，有客观依据）按 0-100 自评分正常给分；"
            "疑似失败（结论被否但可能是谱图噪声/数据质量问题，归因不可靠）"
            "必须 scope 标注\"待复现\"；归因完全不明的不写卡。"
            "新方案/修复结论待用户确认或验证后再写成功经验（EXPERIENCE，必须过确认关）。"
        )
    else:
        memory_prompt = (
            "【记忆检索纪律】按三接入点使用记忆（经验积累-复用闭环）："
            "1) 规划前——semantic_search_memory 检索相似任务与成功经验（success_label=success），"
            "search_memory 关键词补充（失败原因查 FAILURE_CASES 类别、layer=failure）；"
            "2) 生成中——把已检索到的失败模式（failure_type/failure_reason）转化为当前方案约束，"
            "避免重复探索；"
            "3) 失败后——按失败类型检索修复方案；失败本身是客观反馈，"
            "用 write_experience_card 写失败案例（FAILURE_CASES，success_label=failed，"
            "无需用户确认）。失败分两类：确定失败（工具报错/数据库无命中/计算失败，"
            "有客观依据）按 0-100 自评分正常给分；疑似失败（结论被否但可能是谱图噪声/数据"
            "质量问题，归因不可靠）必须 scope 标注\"待复现\"；归因完全不明的不写卡。"
            "新方案/修复结论待用户确认或验证后再写成功经验（EXPERIENCE，必须过确认关）。\n"
            "【经验继承纪律】禁止以\"质量相同/谱图相似\"为由跨化合物继承结构结论："
            "同分异构体（PMF 位点异构体等）分子式与 [M+H]+ 必然相同，质量/谱图相似不能证明"
            "是同一化合物。检索到的旧卡只可继承方法论（判据/排除逻辑/失败教训），"
            "禁止把其他化合物的取代基位置/SMILES 等具体结论直接套用，除非当前谱图能独立验证；"
            "当前化合物必须独立走完四步协议。写卡时，取代基位置等字段未由 MS/MS 唯一确定的，"
            "必须写明候选集合与不可分原因，禁止写成唯一确证结论。"
        )
    base_tools = [web_fetch] + MSMS_CALC_TOOLS
    os.makedirs(workspace_dir, exist_ok=True)
    main_agent = MainAgent(
        base_url=config.base_url, api_key=config.api_key, model=config.model,
        verbose=verbose, max_print_chars=max_print_chars,
        bind_terminal=True, workspace=workspace_dir, memory=memory_dir,
        tools=get_tool_schemas(memory_tools + base_tools),
        tool_functions=get_tool_functions(memory_tools + base_tools),
        agent_prompt=(
            "你是质谱解谱总控 main_agent。"
            "每次用户提问后，先判断问题结构，再选组织形式："
            "①子任务彼此独立（如多张谱并行解析）→ dispatch_sub_agents 分发；"
            "②任务有先后依赖、后一步要用前一步的结果（谱图解析→碎裂机理→谱库验证→结构生成，"
            "或 产出→评审→修改 循环）→ dispatch_sub_agent_pipeline 接力，"
            "前序输出会自动注入后续阶段，禁止自己手动串联多次分发；"
            "③结论冲突或多视角协商（如候选结构矛盾、失败归因疑为噪声）→ "
            "dispatch_sub_agent_meeting 开会仲裁，普通任务禁止开会。"
            "workspace 是团队共享文件库。"
            "最终回答必须融合子智能体结果，给出候选化学式排序、置信度评估与风险提示；"
            "回答结论先行——第一句给出判定结论（判了什么/置信度），细节随后；"
            "汇总子智能体时给出裁决与依据，不要罗列每个子智能体的完整过程；"
            "区分已验证（工具输出/规则原文）与假设，不得把假设说成事实；"
            "不使用 emoji；简单问题直接答，不过度结构化。"
            "如果用户问题不明确或信息不足，你可以先提问澄清补全。"
            "【数值计算纪律】涉及精确质量/DBE、ppm 偏差、分子式枚举、同位素峰型、互补离子、"
            "中性丢失的任何数值计算，必须调用 calc_exact_mass / calc_ppm / enumerate_formulas / "
            "calc_isotope_pattern / find_complementary_ions / match_neutral_loss 工具；"
            "面对多个候选骨架类别（黄酮/黄烷醇/糖苷/萜类）时，用 evaluate_structure_hypotheses "
            "一次性裁决（DBE+诊断离子客观判定），拿到的裁决表直接引用，禁止逐个假设反复验算。"
            "严禁心算，严禁用 execute 手写脚本计算——工具返回的 JSON 就是最终数值。"
            "简单数值问题自己用 calc_* 工具算完直接回答；需要谱图整体解析的任务才 dispatch 子智能体。"
            f"{memory_prompt}"
            "【记忆写入纪律】每条记忆用 0-100 自评分给出可信度（confidence），"
            "0-100 全区间可用、不设下限：解谱任务中大多数记忆落在 60-80"
            "（证据中等 60-70，证据较充分 70-80）；证据链完整、多个独立证据互证 → 80-90；"
            "标准答案比对确认或用户明确认可 → 90+；证据薄弱、纯靠猜测、拿不准 → 40-60"
            "（甚至可以更低），越没把握分越低；"
            "数值折算由工具处理，无需关注。"
            "各类记忆出现时机：CONVERSATION 任务中随时可写（不评分）；"
            "EXPERIENCE 结果正确且过确认关才写（用户明确认可或权威来源验证；"
            "结论/规则/策略统一写 EXPERIENCE）；"
            "FAILURE_CASES 判错即写（无需确认）。"
            "确认关：用户未明确认可结论（或未给出正确答案）前，不得把本次任务的"
            "候选结论写成经验——留在会话回答里即可；同一轮交互只给了数据/问题、"
            "未给答案时，也不得写任何经验。"
            "【记忆反馈】复用记忆后按结果主动上报，无需自行修改分数："
            "结果正确 → update_memory(result=\"success\")；"
            "结果错误 → update_memory(result=\"failure\", evidence=\"<证据内容>，来源：<出处>\")——"
            "evidence 必须包含明确的证据内容与来源（skill 原文/知识库条目/数据库记录/标准答案，"
            "写明具体出处），拿不出具体来源=无证据，一律不得报 failure（工具同样拒绝空 evidence），"
            "只能报 result=\"unknown\"；"
            "结果错误但给不出证据（疑为噪声）→ update_memory(result=\"unknown\")。"
            "【经验卡片与分层】经验卡用 write_experience_card 写，只有两类："
            "成功经验→EXPERIENCE，失败案例→FAILURE_CASES；"
            "会话中的临时信息走 write_memory（不评分、不拆卡）。"
            "每张卡必填 task_goal（任务目标）、success_label（success/failed）、"
            "reusable_lesson（可复用经验）；失败卡还要写 failure_type"
            "（只能选 tool_error/analysis_error/constraint_violation/data_missing/unknown，"
            "检索修复方案靠它，写其他值会被拒绝）和 failure_reason（判错的具体原因，"
            "禁止泛泛描述；描述不出来就直接归类到 unknown，不写卡）；"
            "metric_dict 可带 JSON 指标。"
            "拆卡纪律：一条卡只装一个能独立验证的结论；结论多就先写整体草稿，"
            "再按字段拆成多张卡。每张卡用 field 标注结论对应哪个字段，按解析顺序："
            "分子式→field=\"molecular_formula\"、母核→field=\"mother_core\"、"
            "取代基数量/种类→field=\"substituent_count\"、"
            "取代基位置→field=\"substituent_position\"、SMILES→field=\"smiles\""
            "（其他主题可扩展，≤50 字符）；检索可按 field 过滤。"
            "scope 写适用范围：保守记录的成功卡标\"待验证\"，"
            "疑似失败卡标\"待复现\"（归因不明的不写卡）。"
            "近似条目处理：write_experience_card 若返回\"检测到同字段近似条目\"提示，"
            "说明库里有结论相近的旧卡（工具不再自动合并，本次未落盘）——"
            "两卡结论可并存（同一化合物/同一方法论不同证据）→ 调用 update_memory "
            "总结两篇并集写回旧卡；结论不同（不同化合物/不同结论）→ 用带化合物名的"
            "独立标题重新 write_experience_card 新建。禁止覆盖式合并，禁止丢结论。"
            "记忆分'层'组织（layer 字段）：strategy 策略摘要（EXPERIENCE）、"
            "long-term 长期经验（EXPERIENCE）、failure 失败案例（FAILURE_CASES）、"
            "short-term 短期任务（CONVERSATION）；检索可传 layer 过滤。"
        ),
        name="main_agent",
        description="将质谱解谱任务分发到各专业子智能体，综合生成最终化学式候选列表。",
        aprint_output_dir=main_result_dir,
        constitution=None, project_root=None,
        skill_dirs=_discover_skill_dirs(os.path.dirname(os.path.abspath(__file__))),
    )
    main_agent.register_sub_agents(sub_agents)
    main_agent.enable_sub_agent_dispatch_tool()
    main_agent.enable_sub_agent_meeting()
    main_agent.enable_sub_agent_pipeline()
    return main_agent, sub_agents


def _print_debug_dispatch_results(main_agent: MainAgent):
    payload = main_agent.last_dispatch_results
    if not payload:
        return
    print("\n[Dispatch Debug]")
    print("dispatch_mode:", payload.get("dispatch_mode"))
    print("ok:", payload.get("ok"))
    print("total_elapsed_sec:", payload.get("total_elapsed_sec"))
    for item in payload.get("results", []):
        print(f"- {item.get('task_id')} | {item.get('agent_name')} | success={item.get('success')} | elapsed={item.get('elapsed_sec')}s")


def parse_args():
    parser = argparse.ArgumentParser(description="运行质谱解谱多智能体系统。")
    parser.add_argument("--config", default="config/default.py")
    parser.add_argument("--system-prompt", default=DEFAULT_SYSTEM_PROMPT)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--memory", default="memory")
    parser.add_argument("--sub-agent-spec", default="config/default_sub_agents.json")
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--max-print-chars", type=int, default=1200)
    parser.add_argument("--result-dir", default="result/multi_agent")
    return parser.parse_args()


def run_interactive(config_path, system_prompt, workspace, memory, sub_agent_spec_path,
                    max_steps, verbose, max_print_chars, result_dir):
    project_root = os.path.dirname(os.path.abspath(__file__))
    resolved_result_root = _resolve_path(project_root, result_dir)
    run_id = datetime.now().strftime("run_%Y%m%d_%H%M%S")
    resolved_result_dir = os.path.join(resolved_result_root, run_id)
    os.makedirs(resolved_result_dir, exist_ok=True)
    resolved_workspace = _resolve_path(project_root, workspace) if workspace else os.path.join(resolved_result_dir, "workspace")
    resolved_memory = _resolve_path(project_root, memory) if memory else os.path.join(resolved_workspace, "memory")
    os.makedirs(resolved_workspace, exist_ok=True)
    os.makedirs(resolved_memory, exist_ok=True)

    sub_agent_specs = _load_sub_agent_specs(project_root, sub_agent_spec_path)
    print("[Config]", _resolve_path(project_root, config_path))
    print("[Workspace]", resolved_workspace)
    print("[Memory]", resolved_memory)
    print("[Result Dir]", resolved_result_dir)
    for spec in sub_agent_specs:
        print(f"- {spec['name']} | {spec['description']}")

    config = load_config(_resolve_path(project_root, config_path))
    main_agent, sub_agents = build_multi_agent(
        config, sub_agent_specs, verbose, max_print_chars,
        resolved_result_dir, resolved_workspace, resolved_memory,
    )

    startup_system_prompt = _build_bootstrap_system_prompt(system_prompt, resolved_memory)
    routing_context = main_agent.build_sub_agent_context()
    combined_system_prompt = startup_system_prompt + "\n\n" + routing_context

    print("\n输入 exit 或 quit 结束。\n")
    messages = [{"role": "system", "content": combined_system_prompt}]
    messages.append({"role": "user", "content": BOOTSTRAP_USER_PROMPT})
    first_result = main_agent.react_invoke(messages=messages, max_steps=max_steps)
    messages.append({"role": "assistant", "content": str(first_result)})

    try:
        while True:
            try:
                user_input = input("User> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n结束会话。")
                break
            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                print("结束会话。")
                break
            messages.append({"role": "user", "content": user_input})
            result = main_agent.react_invoke(messages=messages, max_steps=max_steps)
            messages.append({"role": "assistant", "content": str(result)})
            print(f"\nAssistant> {result}\n")
            _print_debug_dispatch_results(main_agent)
    finally:
        main_agent.close_terminal()
        for agent in sub_agents.values():
            agent.close_terminal()


def main():
    args = parse_args()
    run_interactive(args.config, args.system_prompt, args.workspace, args.memory,
                    args.sub_agent_spec, args.max_steps, not args.quiet,
                    args.max_print_chars, args.result_dir)


if __name__ == "__main__":
    main()
