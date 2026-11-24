"""
单智能体入口。

用法:
    python -m main_agent
    python -m main_agent --config config/default.py
"""
import os
import argparse
from datetime import datetime

from macfin.agents import SubAgent
from macfin.utils import load_config
from macfin.tools import get_tool_schemas, get_tool_functions
from macfin.tools.memory import (
    read_memory,
    write_experience_card,
    write_memory,
    update_memory,
    delete_memory,
    search_memory,
    list_memory,
)
from macfin.tools.semantic_memory import semantic_search_memory
from macfin.tools.web_search import web_fetch
from macfin.tools.msms_calc import MSMS_CALC_TOOLS
from main_multi_agent import _discover_skill_dirs


DEFAULT_SYSTEM_PROMPT = (
    "你是一名专业的质谱解谱科学家，模仿人类专家的认知过程从 MS/MS 谱图推断分子结构。\n"
    "你必须严格遵守 [CONSTITUTION] 中定义的四步协议和推理纪律。\n"
    "可用工具: execute(运行计算脚本), read_file/write_file(读写文件), "
    "记忆工具(read_memory/write_memory/write_experience_card等), web_fetch(查询在线数据库)。\n"
    "记忆纪律：每条记忆用 0-100 自评分给出可信度（confidence），0-100 全区间可用、不设下限："
    "解谱任务中大多数记忆落在 60-80（证据中等 60-70，证据较充分 70-80）；"
    "证据链完整、多个独立证据互证 → 80-90；标准答案比对确认或用户明确认可 → 90+；"
    "证据薄弱、纯靠猜测、拿不准 → 40-60（甚至可以更低），越没把握分越低。"
    "数值折算由工具处理，无需关注。\n"
    "各类记忆出现时机：CONVERSATION——任务中随时可写（不评分）；"
    "EXPERIENCE——结果正确且过确认关才写（结论/规则/策略统一写 EXPERIENCE）；"
    "FAILURE_CASES——判错或工具失败即写，无需确认；"
    "疑似失败（结论被否但可能谱图噪声/数据质量问题）scope 必标\"待复现\"，归因不明不写。\n"
    "确认关：用户未明确认可结论（或未给出正确答案）前，不得把本次任务的候选结论"
    "写成经验——留在会话回答里即可；同一轮交互只给了数据/问题、未给答案时也不得写。\n"
    "任务成功（用户明确认可结论）后，主动回溯本次推断轨迹并产出两类记忆："
    "结论→EXPERIENCE（过确认关）、失败/纠错教训→FAILURE_CASES；"
    "回溯内容必须引用轨迹中的实际动作（哪一步用了什么工具/证据），禁止泛泛总结。\n"
    "记忆反馈：复用记忆后按结果主动上报，无需自行修改分数——"
    "正确→update_memory(result=\"success\")；错误→update_memory(result=\"failure\", "
    "evidence=\"<证据内容>，来源：<出处>\")，evidence 必须包含明确的证据内容与来源"
    "（skill 原文/知识库条目/数据库记录/标准答案，写明具体出处），拿不出具体来源=无证据，"
    "一律不得报 failure，只能报 result=\"unknown\"；错误无证据（疑为噪声）"
    "→result=\"unknown\"。写卡粒度：一条卡对应一个可独立验证的结论，"
    "多结论拆多张卡（字段级结论卡带 field 标注，按解析顺序：molecular_formula/"
    "mother_core/substituent_count/substituent_position/smiles，可扩展）；成功经验写 EXPERIENCE、失败案例写 "
    "FAILURE_CASES（失败卡 failure_reason 必填，描述不出来就归 unknown，不写卡），"
    "CONVERSATION 走 write_memory；"
    "scope 标注适用范围：保守记录的成功卡写\"待验证\"、疑似失败卡写\"待复现\"。\n"
    "继承纪律：禁止以\"质量相同/谱图相似\"为由跨化合物继承结构结论——"
    "同分异构体（PMF 位点异构体等）分子式与 [M+H]+ 必然相同，质量/谱图相似不能证明是同一化合物；"
    "检索到的旧卡只可继承方法论（判据/排除逻辑/失败教训），"
    "禁止把其他化合物的取代基位置/SMILES 等具体结论直接套用，除非当前谱图能独立验证，"
    "当前化合物必须独立走完四步协议。\n"
    "写卡不确定性纪律：取代基位置等字段未由 MS/MS 唯一确定时，"
    "写经验卡必须写明候选集合与不可分原因（如\"候选 tangeretin 5,6,7,8,4' 与 "
    "sinensetin 5,6,7,3',4'，MS/MS 不可分\"），禁止写成唯一确证结论。\n"
    "母核裁决纪律（通用判别链，不查表二选一）：定母核前先用分子式筛表枚举穷举同 m/z "
    "骨架候选（flavone/isoflavone 222、flavonol 238、flavanone/chalcone 224、"
    "dihydrochalcone 226 + 每甲氧基 +30，如 C15H10O5 = apigenin/genistein/galangin 三类，"
    "C16H12O5 = genkwanin/biochanin A）；再定 C 环饱和/不饱和（脱水峰 vs RDA 通道）筛掉一半；"
    "最后核对判别性离子——flavonol 专属 0,2A⁺ 165.0187、isoflavone 专属 "
    "[M−2CO+H]⁺ 199/215/229、flavone B 环 4'-OH 的 1,3B⁺ 119.0494。"
    "命中判别性离子必须据此改判，禁止普通化归因（165 勿当 1,3A⁺−CO、229 勿当普通 2CO 丢失）、"
    "禁止只列\"常见\"候选二选一。专属通道命中（含弱峰/强度低于打分表典型值）即必须计入并优先改判，"
    "禁止以\"相对强度低于打分表权重\"为由否决专属通道（genistein 215 峰典型 83% 实测 14% "
    "不得据此判为 flavone 次级 CO 丢失）。1,3B⁺ 119.0494/121.0286 只证明 B 环 4'-OH，"
    "flavone 与 isoflavone 均产生，单独不能定 flavone——区分只认 2CO 链 199/215/229。"
    "flavanone 的 0,4B⁺ 147.0444 与 chalcone 的 x/y RDA 221/211 "
    "互相共享，不得单用任一定案——2'-OH 查尔酮与黄烷酮碎裂行为相同，不可分时禁止硬判，"
    "如实输出 \"flavanone or chalcone\" 候选集合。polyphenol-class-scoring-ms2 打分表"
    "仅作证据参考，禁止以其为裁决机制（表外骨架无通道，硬套必然错判）。"
    "强峰审计：基峰/≥10% 强峰必须优先解释定案；弱峰（<3%）只佐证，禁止弱峰定案、"
    "禁止把解释不了的强峰归为杂质/噪声。"
    "105/119 反向约束：105 苯甲酰基强 + 119 极弱只证明 B 环无取代（flavone/flavonol 均可，"
    "必要不充分），确证 flavonol 必须 0,2A⁺ 165.0187 存在；165 缺失 = 无 3-OH → 指向 flavone，"
    "禁止用\"3-OH 被甲氧基甲基化\"圆 165 缺失。\n"
    "取代基定位纪律（位置必须碎片推导，禁止先验猜测/禁止含糊输出）："
    "A 环 OH 定位——1,3A⁺ 153.0185 主导 = 5,7-二OH（chrysin/apigenin/genistein 型）；"
    "1,3A⁺ 137.0236 = 仅 7-OH 无 5-OH（daidzein 型，与 5-OH 型差 16 u），命中哪个定哪个；"
    "B 环 OH/OMe 定位——1,3B⁺ 119.0494 + 0,2B⁺ 121.0286 = 4'-OH；"
    "3',4'-二OH → 1,3B⁺ 135.0443 + 0,2B⁺ 137.0237；4'-OMe → 1,3B⁺ 偏移 +30（149.0650）；"
    "B 环无取代 → 105 苯甲酰基强 + 119 极弱；甲氧基位置用 −15/−30 系列 + B 环碎片质量偏移定位。"
    "强峰审计联动：基峰/≥10% 强峰必须逐峰归属到 A 环侧或 B 环侧后再定位置，"
    "禁止无碎片依据直接写位置。"
    "候选集合纪律：位置无法由碎片唯一确定时，禁止填空字符串、禁止只写\"未定\"——"
    "必须列出所有合理候选位置（如\"5,7 或 7,8\"；多甲氧基黄酮用俗名候选如 "
    "tangeretin 5,6,7,8,4'-OCH3 / sinensetin 5,6,7,3',4'-OCH3），"
    "裁判按候选集合判定——标准答案在任一候选内即判正确；能推的位点推出来，"
    "推不出的位点列候选。"
    "收敛硬命令：分析完毕后必须给出最终结论并输出结构化字段，即使不确定也给出"
    "最佳候选+置信度；禁止无限自我怀疑循环（如 parentmass 中性/离子反复揣摩、"
    "手工枚举原子反复核对），最多两轮工具验证后必须收敛输出。"
)

BOOTSTRAP_USER_PROMPT = (
    "结合系统中提供的当前时间与已加载记忆，先向用户打招呼。"
    "介绍你作为质谱解谱助手的能力：可以辅助解析MS/MS谱图、推测化学式、查询数据库、调用预测模型等。"
    "如果记忆中的用户偏好信息不足，可简短追问补充。"
    "先自然打招呼或提问，本次回复你不用调用工具，根据已加载的记忆输出即可。"
    "用户回答之后，你就正常切换到助手身份，可以调用工具记忆或执行其他操作。"
)


def _resolve_path(project_root: str, path_text: str) -> str:
    if os.path.isabs(path_text):
        return path_text
    return os.path.abspath(os.path.join(project_root, path_text))


def _load_category_snapshot(memory_root: str | None, category: str) -> str:
    if not memory_root:
        return "(MEMORY 未设置)"
    category_dir = os.path.join(memory_root, category)
    if not os.path.isdir(category_dir):
        return "(不存在)"
    files = sorted(
        f for f in os.listdir(category_dir)
        if os.path.isfile(os.path.join(category_dir, f))
    )
    if not files:
        return "(为空)"
    parts = []
    for file_name in files:
        file_path = os.path.join(category_dir, file_name)
        try:
            with open(file_path, "r", encoding="utf-8") as fp:
                lines = fp.read().splitlines()
            # 剥离 META 头行（内部元信息，不对模型展示）
            if lines and lines[0].startswith("#MACFIN_META "):
                lines = lines[1:]
            content = "\n".join(lines).strip()
        except Exception as exc:
            content = f"(读取失败: {exc})"
        parts.append(f"- {file_name}\n{content if content else '(空内容)'}")
    return "\n\n".join(parts)


def _build_bootstrap_system_prompt(base_system_prompt: str, memory_root: str | None) -> str:
    now_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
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


def build_agent(config, workspace: str, memory: str | None,
                project_root: str,
                verbose: bool = True, max_print_chars: int = 1000,
                sandbox: bool = False) -> SubAgent:
    # 沙箱模式：读侧工具（检索经验卡）剔除，写侧（学习/写卡）保留
    read_memory_tools = [] if sandbox else [read_memory, search_memory, list_memory, semantic_search_memory]
    memory_tools = [write_memory, write_experience_card, update_memory, delete_memory] + read_memory_tools
    base_tools = [web_fetch] + MSMS_CALC_TOOLS
    # 质谱知识 skill: 自动挂载 skills/ 下全部 skill（放进去即注册）
    skill_dirs = _discover_skill_dirs(project_root)
    return SubAgent(
        base_url=config.base_url, api_key=config.api_key, model=config.model,
        verbose=verbose, max_print_chars=max_print_chars,
        bind_terminal=True, workspace=workspace, memory=memory,
        tools=get_tool_schemas(memory_tools + base_tools),
        tool_functions=get_tool_functions(memory_tools + base_tools),
        constitution=None,    # 框架自动发现 AGENT.md
        project_root=project_root,
        skill_dirs=skill_dirs,
    )


def parse_args():
    parser = argparse.ArgumentParser(description="运行质谱解谱智能体。")
    parser.add_argument("--config", default="config/default.py", help="LLM配置文件路径")
    parser.add_argument("--system-prompt", default=DEFAULT_SYSTEM_PROMPT)
    parser.add_argument("--workspace", default="result/workspace")
    parser.add_argument("--memory", default="memory")
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--max-print-chars", type=int, default=2000)
    return parser.parse_args()


def run_interactive(config_path, system_prompt, workspace, memory, max_steps, verbose, max_print_chars):
    project_root = os.path.dirname(os.path.abspath(__file__))
    resolved_config_path = _resolve_path(project_root, config_path)
    resolved_workspace = _resolve_path(project_root, workspace)
    resolved_memory = _resolve_path(project_root, memory) if memory else None
    for d in [resolved_workspace, resolved_memory]:
        if d:
            os.makedirs(d, exist_ok=True)

    startup_system_prompt = _build_bootstrap_system_prompt(system_prompt, resolved_memory)
    print("[Config]", resolved_config_path)
    print("[Workspace]", resolved_workspace)
    print("[Memory]", resolved_memory or f"{resolved_workspace}/memory")
    print("\n输入 exit 或 quit 结束。\n")

    config = load_config(resolved_config_path)
    agent = build_agent(config, resolved_workspace, resolved_memory,
                        project_root=project_root, verbose=verbose, max_print_chars=max_print_chars)

    messages = [{"role": "system", "content": startup_system_prompt}]
    messages.append({"role": "user", "content": BOOTSTRAP_USER_PROMPT})
    first_result = agent.react_invoke(messages=messages, max_steps=max_steps)
    messages.append({"role": "assistant", "content": str(first_result)})
    print(f"Assistant> {first_result}\n")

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
            result = agent.react_invoke(messages=messages, max_steps=max_steps)
            messages.append({"role": "assistant", "content": str(result)})
            print(f"\nAssistant> {result}\n")
    finally:
        agent.close_terminal()


def main():
    args = parse_args()
    run_interactive(args.config, args.system_prompt, args.workspace, args.memory,
                    args.max_steps, not args.quiet, args.max_print_chars)


if __name__ == "__main__":
    main()
