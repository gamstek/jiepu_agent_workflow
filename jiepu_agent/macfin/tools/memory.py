"""
Memory tools using directory-per-category and file-per-chunk storage.

Layout under $MEMORY:
- category is a directory, e.g. $MEMORY/IDENTITY
- each chunk is a file under that category directory
- chunk title equals file name

Index is derived dynamically from sorted file names (1-based).
"""

import functools
import json
import os
import shlex
import time
from typing import Any, Dict, List, Literal, Optional

from .terminal_binding import get_executor_from_kwargs, terminal_tool
from .semantic_memory import MEMORY_IO_LOCK, rebuild_memory_index


def _memory_locked(func):
    """记忆写路径串行化装饰器：持 MEMORY_IO_LOCK（RLock 可重入，嵌套调用安全）。

    batch --concurrency>1 与 web 多会话都在 web 服务进程内并发写记忆目录，
    撞名加序号（exists 检查+写入非原子）、相似合并（读改写）、驱逐、索引重建
    都是读-改-写路径，必须串行。wraps 保留 __name__/__doc__ 供工具按名注册。
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with MEMORY_IO_LOCK:
            return func(*args, **kwargs)
    return wrapper


MAX_CHUNKS_PER_CATEGORY = 1000
# 驱逐保护阈值（= 初始写入下限）：仅当类别满且最低置信度块低于该值时才会被
# 驱逐；高置信度经验受保护。新写入的初始置信度不得低于该值——
# 低于删除线的记忆写入即处于可被驱逐状态，没有保留意义。
EVICT_CONFIDENCE_THRESHOLD = 0.6

# 记忆块元信息（置信度/适用范围）：以文件首行 "#MACFIN_META {...}" 存储。
# 置信度表示经验可信度（0~1），适用范围描述该经验适用的场景。
META_PREFIX = "#MACFIN_META "
# 默认置信度 = 删除线（保守记录档的最低值），保证不传 confidence 的写入
# 也不会低于驱逐保护线。分层标准见 main_multi_agent.py 的【记忆分层纪律】。
DEFAULT_CONFIDENCE = 0.6
# —— 置信度动态模型（评价可信度，不评价活跃度）——
# 验证增益：复用记忆后反馈 result="success"（或内容未变的 update）→ +USAGE_CONFIDENCE_STEP，封顶 1.0
# 证伪降分：result="failure"（evidence 必填）→ -FAILURE_CONFIDENCE_STEP，跌破删除线自动删除
# 归因不明：result="unknown" → -UNKNOWN_CONFIDENCE_STEP，scope 追加"待复现"
# 修正重置：update 改了内容 → 置信度重置到删除线（新内容未经验证，从头积累）
# 检索/读取命中不涨分——置信度只认验证反馈，使用痕迹（last_used/used_count）单独记录
# 长期不用 ≠ 淘汰：化合物经验可能很久才被问一次，不因闲置而降级。
# last_used 单独记录，仅在驱逐时作为次级排序（同置信度时旧者优先淘汰）。
# 注：无 partial 档——拆卡纪律下一条卡对应一个可独立验证的结论（按 field 拆），
# 判定只有成功/证伪/归因不明三态；卡内任何断言被证伪即整卡 failure。
USAGE_CONFIDENCE_STEP = 0.03
# 初始评分上限：四档 0.6~0.8，模型自评无权直接给 0.8+；
# 0.8 以上只能靠复用验证（+0.03 封顶 1.0）或用户确认（update_memory 显式提分）达到。
INITIAL_CONFIDENCE_CEILING = 0.8
FAILURE_CONFIDENCE_STEP = 0.1
UNKNOWN_CONFIDENCE_STEP = 0.03
# 证伪删除线：failure 降分后严格低于该值 → 自动删除（0.65 卡错一次 → 0.55 贴线保命，
# 再错 → 0.45 删；低档卡一次证伪出局）。写卡拒绝/驱逐线仍为 EVICT_CONFIDENCE_THRESHOLD(0.6)。
DELETE_CONFIDENCE_THRESHOLD = 0.55

# —— 经验卡片动态更新（main.pdf 设计：相似合并/冲突提示）——
# 相似合并：写入前与同类别存量做语义余弦，超过该阈值的近似条目合并进旧条目（取 min）。
# 冲突提示：同 task_goal 且 success_label 相反（success↔failed）时，不再自动降级——
# 矛盾交由使用时的失败反馈（result="failure"）自然消解，写卡仅返回人工核对提示。
# 过时淘汰仅随上述两者发生（不做时间衰减——冷门化合物经验依然有效）。
# 阈值 0.70：Qwen3-Embedding-4B last-token pooling 下，卡片正文（~60 汉字）
# 同任务重复卡实测余弦 ~0.74，0.85 过严永不触发；合并仍有二次门控
# （task_goal 相等/互含 且 success_label 相同）兜底，0.70 不会误吞不同任务卡。
MERGE_SIMILARITY_THRESHOLD = 0.70

# 失败类型强制枚举（main.pdf 三接入点第 3 条"按 failure_type 检索修复方案"，
# 检索一致性依赖写卡与查询用同一套取值——自由文本会破坏匹配，故硬约束）
FAILURE_TYPES = {
    "tool_error",          # 工具错误（脚本崩溃/接口失败/数据读取失败）
    "analysis_error",      # 分析错误（碎片归属错/分子式判错/结论推理错误）
    "constraint_violation",# 约束冲突（违反 DBE/氮规则/化学价约束）
    "data_missing",        # 数据缺失（谱图信息不足/关键峰缺失）
    "unknown",             # 未知（归因不明，scope 需标"待复现"）
}

ALLOWED_CATEGORIES = {
    "IDENTITY",
    "PREFERENCES",
    "CONVERSATION",
    "KNOWLEDGE",
    "EXPERIENCE",
    "REFLECTION",
    "FAILURE_CASES",
}

MemoryCategory = Literal[
    "IDENTITY",
    "PREFERENCES",
    "CONVERSATION",
    "KNOWLEDGE",
    "EXPERIENCE",
    "REFLECTION",
    "FAILURE_CASES",
]

# —— 功能分层（main.pdf 四层 × 现有六类语义分类的融合）——
# 层以 META.layer 字段存储（strategy/long-term/failure/short-term），检索可按层过滤；
# 语义类别目录保持不变（基础设施），写入时按类别自动推导层，也可显式传参覆盖。
LAYER_ALLOWED = {"strategy", "long-term", "failure", "short-term"}
LAYER_BY_CATEGORY = {
    "CONVERSATION": "short-term",   # 短期任务记忆：当前任务连续性
    "KNOWLEDGE": "long-term",       # 长期经验记忆：跨任务规律
    "EXPERIENCE": "long-term",      # 长期经验记忆：跨任务规律
    "REFLECTION": "strategy",       # 策略摘要记忆：高层有效模式
    "FAILURE_CASES": "failure",     # 失败案例记忆：避免重复错误
    "IDENTITY": None,               # 智能体身份不属于任务层
    "PREFERENCES": None,            # 用户偏好不属于任务层
}


def _default_layer_for(category: str) -> Optional[str]:
    return LAYER_BY_CATEGORY.get(_normalize_category(category).upper())


def _validate_layer(layer: Any) -> Optional[str]:
    if layer is None:
        return None
    if not isinstance(layer, str) or layer.strip() not in LAYER_ALLOWED:
        allowed = ", ".join(sorted(LAYER_ALLOWED))
        return f"Error: unsupported layer. Allowed layers are: {allowed}."
    return None


# field 建议枚举：batch 逐字段比对场景的五类问题（按解析顺序）；交互场景可自由扩展
FIELD_ENUM = ("molecular_formula", "mother_core", "substituent_count",
              "substituent_position", "smiles")
FIELD_MAX_LEN = 50


def _validate_field(field: Any) -> Optional[str]:
    if field is None:
        return None
    if not isinstance(field, str):
        return "Error: field must be a string."
    value = field.strip()
    if len(value) > FIELD_MAX_LEN:
        return f"Error: field too long (max {FIELD_MAX_LEN} chars)."
    # 引号/换行会被 json.dumps 转义成 \" 与 \n（仍单行可解回），
    # 但 search_memory 的 grep 过滤按原始值拼接——含这些字符的 field
    # 会"写入成功但检索永远过滤不到"，与语义检索行为不一致，直接拒绝。
    if '"' in value or "\n" in value or "\r" in value:
        return "Error: field cannot contain quotes or newlines."
    return None


def _get_memory_dir(execute: Any) -> Optional[str]:
    """Get MEMORY directory from bound terminal environment."""
    result = execute("echo ${MEMORY:-}")
    value = (result or "").strip()
    return value if value else None


def _normalize_category(category: str) -> str:
    return category.strip()


def _sanitize_title(title: str) -> str:
    """Model-generated titles may legitimately contain path separators
    (e.g. "MS/MS", "A/B 候选"), which break file-path layout. 清洗为安全
    字符而不是硬拒绝——硬拒绝会让学习轮反复重试同一 title 直到超时。"""
    return (title or "").strip().replace("/", "-").replace("\\", "-") \
        .replace("\n", " ").replace("\r", " ")


def _validate_component(name: str, field_name: str) -> Optional[str]:
    """Validate path component used in memory directories/files."""
    if not isinstance(name, str) or not name.strip():
        return f"Error: {field_name} cannot be empty."

    cleaned = name.strip()
    if "/" in cleaned or "\\" in cleaned:
        return f"Error: {field_name} cannot contain path separators."
    if cleaned in {".", ".."}:
        return f"Error: invalid {field_name}."
    if "\n" in cleaned or "\r" in cleaned:
        return f"Error: {field_name} cannot contain newlines."

    return None


def _validate_allowed_category(category: str) -> Optional[str]:
    """Validate category against predefined allowed category names."""
    normalized = _normalize_category(category).upper()
    if normalized not in ALLOWED_CATEGORIES:
        allowed = ", ".join(sorted(ALLOWED_CATEGORIES))
        return (
            "Error: unsupported category. "
            f"Allowed categories are: {allowed}."
        )
    return None


def _resolve_chunk_file_by_idx(execute: Any, category_dir: str, idx: int) -> str:
    """Resolve chunk file name by 1-based index from sorted file names."""
    command = (
        "bash -lc "
        + shlex.quote(
            "dir=$1; pick=$2; "
            "name=$(find \"$dir\" -mindepth 1 -maxdepth 1 -type f -printf '%f\\n' | LC_ALL=C sort | sed -n \"${pick}p\"); "
            "printf '%s' \"$name\""
        )
        + f" -- {shlex.quote(category_dir)} {idx}"
    )
    return (execute(command) or "").strip()


def _parse_meta_line(line: str) -> Dict[str, Any]:
    """Parse first-line metadata "#MACFIN_META {...}" into meta dict.

    Keys: confidence, scope, last_used (epoch 秒，None=未知/旧记忆), used_count,
    layer (功能分层 strategy/long-term/failure/short-term，None=未分层旧数据),
    created_at (卡片创建时间戳，None=旧数据),
    field (结论主题标签，如 molecular_formula/mother_core/substituent_count/substituent_position/smiles，
    None=旧数据/未标注).
    Pre-existing memories without the new fields stay compatible.
    """
    if line.startswith(META_PREFIX):
        try:
            meta = json.loads(line[len(META_PREFIX):].strip())
        except (ValueError, TypeError):
            meta = {}
        return {
            "confidence": float(meta.get("confidence", DEFAULT_CONFIDENCE)),
            "scope": str(meta.get("scope", "") or ""),
            "last_used": meta.get("last_used"),
            "used_count": int(meta.get("used_count", 0) or 0),
            "layer": meta.get("layer"),
            "created_at": meta.get("created_at"),
            "field": meta.get("field"),
        }
    return {"confidence": DEFAULT_CONFIDENCE, "scope": "",
            "last_used": None, "used_count": 0,
            "layer": None, "created_at": None,
            "field": None}


def _format_meta_line(
    confidence: float,
    scope: str,
    last_used: Optional[float] = None,
    used_count: int = 0,
    layer: Optional[str] = None,
    created_at: Optional[float] = None,
    field: Optional[str] = None,
) -> str:
    """Render the metadata header line prepended to chunk content.

    layer/created_at/field 仅在非 None 时写入 JSON（旧文件字节不变，保持兼容）。
    """
    meta = {
        "confidence": round(float(confidence), 3),
        "scope": str(scope or ""),
        "last_used": last_used,
        "used_count": int(used_count or 0),
    }
    if layer is not None:
        meta["layer"] = layer
    if created_at is not None:
        meta["created_at"] = created_at
    if field is not None:
        meta["field"] = field
    return META_PREFIX + json.dumps(meta, ensure_ascii=False) + "\n"


@_memory_locked
def touch_memory_usage(path: str, use: bool) -> None:
    """检索/读取命中记忆时的惰性元信息更新（失败静默）。

    - use=True（复用命中）：仅记录使用痕迹——刷新 last_used/used_count，
      不改变置信度（置信度只认验证反馈：update_memory result="success" 才 +0.03）
    - use=False（纯读）：仅刷新 last_used，不改变置信度
    - 无变化时不写文件，避免无谓 IO
    """
    try:
        with open(path, "r", encoding="utf-8") as fp:
            first_line = fp.readline()
            rest = fp.read()
    except OSError:
        return
    meta = _parse_meta_line(first_line)
    new_conf = float(meta["confidence"])
    now = time.time()
    last_used = meta.get("last_used")
    used_count = int(meta.get("used_count", 0) or 0)
    if use:
        used_count += 1
    last_used = now
    if (
        abs(new_conf - float(meta["confidence"])) < 0.005
        and last_used == meta.get("last_used")
        and used_count == int(meta.get("used_count", 0) or 0)
    ):
        return
    try:
        with open(path, "w", encoding="utf-8") as fp:
            fp.write(_format_meta_line(
                new_conf, meta["scope"], last_used, used_count,
                meta.get("layer"), meta.get("created_at"), meta.get("field"),
            ))
            fp.write(rest)
    except OSError:
        pass


def _validate_confidence(confidence: Any) -> Optional[str]:
    """校验 0-100 百分制自评分（数值合法性，区间由 _clamp_initial_confidence 压缩）。"""
    try:
        float(confidence)
    except (TypeError, ValueError):
        return "Error: confidence must be a number (0-100 score)."
    return None


def _compress_score(score: float) -> float:
    """0-100 自评分 → 落盘置信度：60-100 线性映射到 [0.6,0.8]（60→0.6、100→0.8）。

    满分只有 0.8——新卡无复用验证历史，模型自评 100 分也只能拿 0.8；
    高分上限由复用反馈（update_memory 微涨）后续解锁，防止零复用虚高
    （0.88 教训：模型刚看完标准答案自评 88 分，直通落盘 0.88）。
    <60 返回 0.0 哨兵（调用方据此拒绝写入，低置信度经验不沉淀）；
    ≤1 的输入视为旧 0-1 自评习惯直传（兼容）。
    """
    if score <= 1:
        return round(float(score), 3)
    if score < 60:
        return 0.0
    return round(0.6 + (float(score) - 60) * 0.005, 3)


def _clamp_initial_confidence(confidence: Any) -> tuple[float, str]:
    """模型 0-100 自评分 → 压缩为初始置信度，不拒绝（防学习轮"拒绝→重试→超时"卡死）。

    正常 0-100 输入静默压缩，不产生任何分数提示；
    非 0-100（乱传）钳制到边界并提示。返回 (压缩后数值, 提示文本)。"""
    value = float(confidence)
    if value > 100:
        value, note = 100.0, f"自评分 {confidence} 超出 0-100，已按 100 分校正"
    elif value < 0:
        value, note = 0.0, f"自评分 {confidence} 超出 0-100，已按 0 分校正"
    else:
        note = ""
    compressed = _compress_score(value)
    if compressed == 0.0:
        # <60 分不写 0.0 卡：钳到驱逐线 0.6 并提示。学习轮主路径的显式拒绝
        # 在 write_experience_card 完成，这里是通用写卡（KNOWLEDGE 等）兜底，
        # 防 0.0 置信度卡占据库容。
        return 0.6, f"自评分 {confidence} 低于 60，按驱逐线 0.6 记录"
    return compressed, note


def _validate_scope(scope: Any) -> Optional[str]:
    if not isinstance(scope, str):
        return "Error: scope must be a string."
    if len(scope) > 200:
        return "Error: scope too long (max 200 chars)."
    if "\n" in scope or "\r" in scope:
        return "Error: scope cannot contain newlines."
    return None


def _category_chunk_metas(category_dir: str) -> List[Dict[str, Any]]:
    """List {"title", "confidence", "scope"} for every chunk in a category.

    Meta is read from each file's first line; files without meta default to
    DEFAULT_CONFIDENCE / empty scope, so pre-existing memories stay compatible.
    """
    metas: List[Dict[str, Any]] = []
    if not os.path.isdir(category_dir):
        return metas
    for title in sorted(os.listdir(category_dir)):
        path = os.path.join(category_dir, title)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fp:
                meta = _parse_meta_line(fp.readline())
        except OSError:
            meta = {"confidence": DEFAULT_CONFIDENCE, "scope": ""}
        metas.append({"title": title, **meta})
    return metas


def _refresh_semantic_index(execute: Any) -> None:
    """写/改/删记忆后重建语义索引，保证 semantic_search_memory 与记忆同步。

    失败静默（索引重建失败不影响主操作结果，下次写记忆再补）。
    """
    try:
        rebuild_memory_index(execute=execute)
    except Exception:
        pass


def _find_lowest_confidence_chunk(category_dir: str) -> Optional[Dict[str, Any]]:
    """找驱逐牺牲品：置信度最低者优先；置信度相同时长期未用者（last_used 旧）优先。

    长期不用只是次级排序，不因闲置而降级——冷门化合物的经验仍受保护。
    """
    metas = _category_chunk_metas(category_dir)
    if not metas:
        return None
    return min(metas, key=lambda m: (m["confidence"], m.get("last_used") or 0.0))


@terminal_tool()
def read_memory(
    category: MemoryCategory,
    idx: Optional[int] = None,
    title: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """Read memory in one category.

    Behavior:
    - If both idx and title are omitted, return all chunks ordered by derived index.
    - If idx is provided, return the specific chunk at that 1-based index.
    - If title is provided, return the specific chunk with exact file-name title.
    - idx and title cannot be provided at the same time.

    Allowed category values:
    - IDENTITY: 智能体自身信息
    - PREFERENCES: 用户偏好信息
    - CONVERSATION: 历史对话信息
    - KNOWLEDGE: 知识层面的信息
    - EXPERIENCE: 经验层面的信息
    - REFLECTION: 反思总结信息
    - FAILURE_CASES: 失败案例（避免重复错误）
    """
    if kwargs.get("memory_root") is not None and kwargs.get("read_only") is True:
        from .memory_store import read_memory as readonly_read
        return json.dumps(readonly_read(kwargs["memory_root"],category,idx,title),ensure_ascii=False)
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    err = _validate_component(category, "category")
    if err:
        return err

    if idx is not None and title is not None:
        return "Error: provide either idx or title, not both."
    if idx is not None and idx < 1:
        return "Error: idx must be >= 1."
    if title is not None:
        title = _sanitize_title(title)
        title_err = _validate_component(title, "title")
        if title_err:
            return title_err

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    category_name = _normalize_category(category)
    category_dir = f"{memory_dir.rstrip('/')}/{category_name}"

    qdir = shlex.quote(category_dir)

    if idx is not None:
        resolved_title = _resolve_chunk_file_by_idx(execute, category_dir, idx)
        if not resolved_title:
            return f"Error: chunk idx {idx} not found in category '{category_name}'."

        chunk_path = f"{category_dir}/{resolved_title}"
        qpath = shlex.quote(chunk_path)
        touch_memory_usage(chunk_path, use=True)  # 命中即复用：只刷使用痕迹，不涨分
        command = (
            "if [ ! -f "
            + qpath
            + " ]; then "
            + "echo \"Error: chunk not found.\"; "
            + "else echo \"---------- "
            + str(idx)
            + ": "
            + resolved_title.replace('"', "")
            + " ----------\"; if head -n 1 "
            + qpath
            + " | grep -q '^#MACFIN_META '; then sed -n '2,$p' "
            + qpath
            + "; else cat "
            + qpath
            + "; fi; fi"
        )
        return execute(command)

    if title is not None:
        resolved_title = title.strip()
        chunk_path = f"{category_dir}/{resolved_title}"
        qpath = shlex.quote(chunk_path)
        touch_memory_usage(chunk_path, use=True)  # 命中即复用
        command = (
            "if [ ! -f "
            + qpath
            + " ]; then "
            + "echo \"Error: chunk not found.\"; "
            + "else if head -n 1 "
            + qpath
            + " | grep -q '^#MACFIN_META '; then sed -n '2,$p' "
            + qpath
            + "; else cat "
            + qpath
            + "; fi; fi"
        )
        return execute(command)

    command = (
        "if [ ! -d " + qdir + " ]; then "
        + "echo \"Error: Memory category not found: "
        + category_name
        + "\"; "
        + "exit 0; "
        + "fi; "
        + "count=$(find "
        + qdir
        + " -mindepth 1 -maxdepth 1 -type f | wc -l | tr -d ' '); "
        + "if [ \"$count\" = \"0\" ]; then echo \"(empty)\"; exit 0; fi; "
        + "idx=1; "
        + "while IFS= read -r f; do "
        + "title=$(basename \"$f\"); "
        + "echo \"---------- ${idx}: ${title} ----------\"; "
        + "if head -n 1 \"$f\" | grep -q '^#MACFIN_META '; then sed -n '2,$p' \"$f\"; else cat \"$f\"; fi; "
        + "echo; "
        + "idx=$((idx+1)); "
        + "done < <(find "
        + qdir
        + " -mindepth 1 -maxdepth 1 -type f | LC_ALL=C sort)"
    )
    return execute(command)


@terminal_tool()
@_memory_locked
def write_memory(
    category: MemoryCategory,
    title: str,
    content: str,
    confidence: float = DEFAULT_CONFIDENCE,
    scope: str = "",
    layer: Optional[str] = None,
    field: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """Create a new chunk file under category directory (title must be unique).

    CONFIRMATION GATE (必须先过确认关再调用本工具): EXPERIENCE 类
    记忆只能写已确认的内容——确认 = 用户对结论的明确认可（用户采纳或纠错之后），
    或权威外部来源交叉验证（文献/数据库/标准品比对）。两者都未满足的候选结论
    （用户尚未确认的解析答案）一律不得写入，无论推理多完整；留在会话回答里即可。

    Each chunk carries metadata: `confidence` (0-100 自评分,系统压缩存储) and `scope`
    (适用范围描述)。类别容量由系统自动管理，无需手动腾位。

    `layer` (功能分层, 可选): strategy/long-term/failure/short-term；缺省按类别
    自动推导（CONVERSATION→short-term, KNOWLEDGE/EXPERIENCE→long-term,
    REFLECTION→strategy, FAILURE_CASES→failure）。

    `field` (结论主题标签, 可选): 标注这条记忆针对哪个可验证问题（如
    mother_core/substituent_count/substituent_position/smiles，可自由扩展）。

    Allowed category values:
    - IDENTITY: 智能体自身信息
    - PREFERENCES: 用户偏好信息
    - CONVERSATION: 历史对话信息
    - KNOWLEDGE: 知识层面的信息
    - EXPERIENCE: 经验层面的信息
    - REFLECTION: 反思总结信息（旧类别，新写入请用 EXPERIENCE）
    - FAILURE_CASES: 失败案例（避免重复错误；建议配合 write_experience_card 使用）
    """
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    category_err = _validate_component(category, "category")
    if category_err:
        return category_err

    allowed_err = _validate_allowed_category(category)
    if allowed_err:
        return allowed_err

    title = _sanitize_title(title)
    title_err = _validate_component(title, "title")
    if title_err:
        return title_err

    conf_err = _validate_confidence(confidence)
    if conf_err:
        return conf_err
    # 初始置信度越界钳制（不拒绝）——模型自评虚高/过低是常态，
    # 拒绝只会触发学习轮"拒绝→重试→超时"卡死（见 _clamp_initial_confidence）。
    confidence, conf_note = _clamp_initial_confidence(confidence)
    scope_err = _validate_scope(scope)
    if scope_err:
        return scope_err

    layer_err = _validate_layer(layer)
    if layer_err:
        return layer_err
    field_err = _validate_field(field)
    if field_err:
        return field_err
    resolved_layer = _default_layer_for(category) if layer is None else layer.strip()

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    category_name = _normalize_category(category)
    category_dir = f"{memory_dir.rstrip('/')}/{category_name}"
    chunk_path = f"{category_dir}/{title.strip()}"

    qdir = shlex.quote(category_dir)
    qpath = shlex.quote(chunk_path)

    check_command = (
        "mkdir -p "
        + qdir
        + "; "
        + "if [ -e "
        + qpath
        + " ]; then "
        + "echo \"Error: Title already exists. Choose another title or update/delete existing chunk first.\"; "
        + "exit 0; "
        + "fi"
    )
    check_result = execute(check_command)
    if check_result:
        return check_result

    # 动态淘汰：类别满时，仅当最低置信度块低于保护阈值、且新块置信度更高时才
    # 淘汰最低者（防止低质量新记录挤掉好经验）；否则拒绝写入并说明原因。
    # 淘汰直接走 Python 删除（终端安全策略禁止 rm）。
    existing = _category_chunk_metas(category_dir)
    if len(existing) >= MAX_CHUNKS_PER_CATEGORY:
        lowest = _find_lowest_confidence_chunk(category_dir)
        lowest_conf = float(lowest["confidence"]) if lowest else None
        if (
            lowest is not None
            and lowest_conf < EVICT_CONFIDENCE_THRESHOLD
            and float(confidence) > lowest_conf
        ):
            os.remove(os.path.join(category_dir, lowest["title"]))
            evicted_note = (
                f" 类别已满:已自动替换低可信度旧条目 '{lowest['title']}'。"
            )
        else:
            if lowest is not None and lowest_conf >= EVICT_CONFIDENCE_THRESHOLD:
                reason = "现有条目均受到保护，无法替换"
            else:
                reason = "新条目可信度不高于现有最低条目"
            return (
                f"Error: 类别已满且无可替换条目（{reason}），写入失败。"
                "建议用 update_memory 改进既有条目。"
            )
    else:
        evicted_note = ""

    # 初始写入：last_used/created_at 记创建时刻（驱逐次级排序用）；层按类别推导或显式传入
    content_with_meta = _format_meta_line(
        confidence, scope, last_used=time.time(),
        layer=resolved_layer, created_at=time.time(),
        field=(field.strip() if field else None),
    ) + content
    _write_chunk_atomic(chunk_path, content_with_meta)
    _refresh_semantic_index(execute)
    conf_suffix = f"（{conf_note}）" if conf_note else ""
    return f"Wrote chunk '{title.strip()}' to category '{category_name}'.{evicted_note}{conf_suffix}"


# ============ 经验卡片（main.pdf 结构化经验条目） ============

_CARD_FIELDS = [
    ("task_goal", "任务目标"),
    ("candidate_solution", "候选方案"),
    ("metric_dict", "度量指标(JSON)"),
    ("success_label", "成功标签"),
    ("failure_type", "失败类型"),
    ("failure_reason", "失败原因"),
    ("reusable_lesson", "可复用经验"),
]

# 注意：模板标签严禁出现"语义描述:"——semantic_memory._index_text 会截断该串，
# 导致卡片 embedding 只剩残段、相似合并失灵。


def _render_card_body(
    task_goal: str,
    candidate_solution: str,
    metric_dict: str,
    success_label: str,
    failure_type: str,
    failure_reason: str,
    reusable_lesson: str,
) -> str:
    """渲染固定 7 行卡片正文（空字段占位 "-"，保证行数稳定可逆解析）。"""
    parts = {
        "task_goal": task_goal.strip() or "-",
        "candidate_solution": candidate_solution.strip() or "-",
        "metric_dict": metric_dict.strip() or "{}",
        "success_label": success_label.strip(),
        "failure_type": failure_type.strip() or "-",
        "failure_reason": failure_reason.strip() or "-",
        "reusable_lesson": reusable_lesson.strip() or "-",
    }
    return "\n".join(f"{label}: {parts[key]}" for key, label in _CARD_FIELDS)


def _parse_card_body(content: str) -> Optional[Dict[str, str]]:
    """按行标签解析卡片正文（返回字段 dict）；旧自由文本 chunk 返回 None。"""
    if content.startswith(META_PREFIX):
        content = content.split("\n", 1)[1] if "\n" in content else ""
    card: Dict[str, str] = {}
    for line in content.splitlines():
        for key, label in _CARD_FIELDS:
            prefix = f"{label}: "
            if line.startswith(prefix):
                card[key] = line[len(prefix):].strip()
                break
    if len(card) < 7:
        return None
    return card


def _write_chunk_atomic(path: str, content_with_meta: str) -> None:
    """整文件原子写：写同目录 tmp 再 os.replace，消灭 heredoc/直写的撕裂写窗口。

    跨进程并发（多个 web 进程写同一目录）下，读者只会看到旧文件或新文件，
    绝不会读到半截内容。失败时清理 tmp 并上抛（工具层转友好错误）。
    """
    tmp_path = f"{path}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fp:
            fp.write(content_with_meta)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _rewrite_chunk_file(
    path: str,
    body: str,
    *,
    confidence: float,
    scope: str,
    last_used: Optional[float],
    used_count: int,
    layer: Optional[str],
    created_at: Optional[float],
    field: Optional[str] = None,
) -> None:
    """整文件替换（Python 直写，与 touch_memory_usage 同风格；供合并/冲突分支复用）。"""
    content_with_meta = _format_meta_line(
        confidence, scope, last_used, used_count, layer, created_at, field
    ) + body
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(content_with_meta)


def _find_conflict_chunk(
    category_dir: str,
    task_goal: str,
    success_label: str,
    exclude_title: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """字段级冲突扫描：同 task_goal（strip 精确相等）且 success_label 相反（success↔failed）。

    旧自由文本 chunk 无法解析为卡片时跳过。
    """
    if success_label not in {"success", "failed"}:
        return None
    opposite = "failed" if success_label == "success" else "success"
    if not os.path.isdir(category_dir):
        return None
    for title in sorted(os.listdir(category_dir)):
        if title == exclude_title:
            continue
        path = os.path.join(category_dir, title)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fp:
                meta = _parse_meta_line(fp.readline())
                body = fp.read()
        except OSError:
            continue
        card = _parse_card_body(body)
        if not card:
            continue
        if card.get("task_goal", "").strip() == task_goal.strip() and card.get(
            "success_label"
        ) == opposite:
            return {"title": title, "path": path, "meta": meta, "card": card}
    return None


def _find_similar_chunk(
    memory_dir: str,
    category_dir: str,
    title: str,
    card_body: str,
) -> Optional[Dict[str, Any]]:
    """语义相似检测：只编码新卡片一条，与 _index 全库向量做余弦，返回同类别 top 候选。

    防御：索引缺失/损坏/长度不齐/embedding 异常 → 返回 None（仅跳过合并不阻塞写入）。
    """
    try:
        import numpy as np
        from .semantic_memory import _embed_texts, _index_text

        index_dir = os.path.join(memory_dir, "_index")
        vectors_path = os.path.join(index_dir, "vectors.npy")
        chunks_path = os.path.join(index_dir, "chunks.json")
        if not (os.path.exists(vectors_path) and os.path.exists(chunks_path)):
            return None
        vectors = np.load(vectors_path).astype(np.float32)
        with open(chunks_path, "r", encoding="utf-8") as fp:
            chunks = json.load(fp)
        if len(vectors) != len(chunks):
            return None
        cat_name = os.path.basename(category_dir)
        cand_idx = [
            i for i, c in enumerate(chunks)
            if c["category"] == cat_name and c["title"] != title
        ]
        if not cand_idx:
            return None
        meta_line = _format_meta_line(DEFAULT_CONFIDENCE, "", layer=None, created_at=None)
        new_vec = _embed_texts(
            [_index_text({"title": title, "content": meta_line + card_body})],
            is_query=False,
        )[0]
        sub_vectors = vectors[cand_idx]
        norms = np.linalg.norm(sub_vectors, axis=1, keepdims=True)
        norms[norms < 1e-12] = 1.0
        nv = np.linalg.norm(new_vec) or 1.0
        scores = (sub_vectors / norms) @ (new_vec / nv)
        best = int(np.argmax(scores))
        score = float(scores[best])
        if score < MERGE_SIMILARITY_THRESHOLD:
            return None
        idx = cand_idx[best]
        return {
            "title": chunks[idx]["title"],
            "content": chunks[idx]["content"],
            "score": score,
        }
    except Exception:
        return None


@terminal_tool()
@_memory_locked
def write_experience_card(
    category: MemoryCategory,
    title: str,
    task_goal: str,
    success_label: Literal["success", "failed"],
    reusable_lesson: str,
    candidate_solution: str = "",
    metric_dict: str = "",
    failure_type: str = "",
    failure_reason: str = "",
    scope: str = "",
    confidence: float = DEFAULT_CONFIDENCE,
    layer: Optional[str] = None,
    field: str = "",
    **kwargs: Any,
) -> str:
    """写入结构化经验卡片（main.pdf 设计的字段级经验条目）。

    CONFIRMATION GATE（必须先过确认关再调用本工具）：本工具写出的经验只有
    用户对结论的明确认可（用户采纳或纠错之后），或权威外部来源交叉验证
    （文献/数据库/标准品比对）后才允许写入；未确认的候选结论（用户尚未确认的
    解析答案）一律不得写入，无论推理多完整，留在会话回答里即可。

    必填字段：task_goal（任务目标）、success_label（成功标签）、
    reusable_lesson（可复用经验）。
    success_label 取值：success / failed（拆卡纪律下一条卡对应一个可独立验证的结论）。
    failure_type 必须取枚举值（非空时必须 ∈）：tool_error（工具错误）/
    analysis_error（分析错误）/ constraint_violation（约束冲突）/
    data_missing（数据缺失）/ unknown（未知）；空串表示不适用（成功卡）。
    三接入点按 failure_type 检索修复方案，枚举一致性是检索生效的前提。
    metric_dict 为 JSON 对象字符串（如 {"ppm": 0.32}），非空时必须是合法 JSON dict。
    confidence 传 0-100 自评分：证据薄弱/纯猜测/拿不准 → 60 以下（**不写入**，
    低置信度经验不沉淀，本工具直接拒绝返回提示）；证据中等 60-70、证据较充分
    70-80、证据链完整/多证据互证 80-95、标准答案比对或用户明确认可 95-100。
    落盘 = 60-100 线性映射到 [0.6,0.8]（60→0.6、100→0.8；88→0.74），
    满分上限由复用反馈（update_memory）微涨解锁，无需关注具体折算。
    layer（功能分层，可选）：strategy/long-term/failure/short-term；缺省按类别
    自动推导。成功经验写 EXPERIENCE，失败案例写 FAILURE_CASES。
    field（结论主题标签，可选）：标注这张卡针对哪个可验证问题。
    推荐枚举（batch 逐字段比对场景，按解析顺序）：molecular_formula（分子式）/
    mother_core（母核）/ substituent_count（取代基数量/种类）/
    substituent_position（取代基位置）/ smiles；交互场景可自由扩展。
    一条卡一个 field 结论——检索可按 field 过滤。
    近似条目（同 field 同成功标签、语义相似 ≥ 阈值）由工具检测并交还调用者
    总结并集后 update_memory 写回；本工具不做覆盖式自动合并（避免跨化合物
    结论互相覆盖）。冲突内容（同 task_goal 相反结论）仅在返回中提示人工核对。
    """
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    # ---- 校验 ----
    category_err = _validate_component(category, "category")
    if category_err:
        return category_err
    allowed_err = _validate_allowed_category(category)
    if allowed_err:
        return allowed_err
    title = _sanitize_title(title)
    title_err = _validate_component(title, "title")
    if title_err:
        return title_err
    if not isinstance(task_goal, str) or not task_goal.strip():
        return "Error: task_goal cannot be empty."
    if len(task_goal) > 500:
        return "Error: task_goal too long (max 500 chars)."
    # success_label 规范化：大小写/同义词统一到小写枚举，识别不了才拒绝
    # （模型随手写 "Success"/"succeeded"/"fail" 是常态，拒绝会触发学习轮重试卡死）。
    _success_synonyms = {
        "success": "success", "succeeded": "success", "successful": "success",
        "ok": "success", "passed": "success", "true": "success",
        "failed": "failed", "fail": "failed", "failure": "failed",
        "failures": "failed", "false": "failed",
    }
    _normalized_label = str(success_label).strip().lower()
    if _normalized_label not in _success_synonyms:
        return "Error: success_label must be one of: success, failed."
    success_label = _success_synonyms[_normalized_label]  # type: ignore[assignment]
    if not isinstance(reusable_lesson, str) or not reusable_lesson.strip():
        return "Error: reusable_lesson cannot be empty."
    if failure_type.strip() and failure_type.strip() not in FAILURE_TYPES:
        allowed = ", ".join(sorted(FAILURE_TYPES))
        return f"Error: unsupported failure_type. Allowed values: {allowed}."
    # 失败卡防呆：归因不明（failure_type=unknown）的失败卡必须用 scope
    # 说明不可靠原因（如"待复现"），否则没有记录价值，拒绝写入。
    if (
        _normalize_category(category) == "FAILURE_CASES"
        and failure_type.strip() == "unknown"
        and not scope.strip()
    ):
        return (
            "Error: FAILURE_CASES with failure_type=unknown requires a non-empty "
            "scope (e.g. \"待复现\") — unknown attribution must state why the "
            "failure is unreliable before it can be recorded."
        )
    if len(failure_reason) > 1000:
        return "Error: failure_reason too long (max 1000 chars)."
    # metric_dict 降级：解析失败/非 dict 不拒绝，忽略 metric 照常写卡——
    # 拒绝只会让学习轮反复重试同一 metric 直到超时。
    metric_note = ""
    if metric_dict.strip():
        try:
            parsed_metric = json.loads(metric_dict)
        except (ValueError, TypeError):
            parsed_metric = None
        if not isinstance(parsed_metric, dict):
            parsed_metric = None
        if parsed_metric is None:
            metric_json = ""
            metric_note = "metric_dict 无法解析，已忽略"
        else:
            metric_json = json.dumps(
                parsed_metric, ensure_ascii=False, separators=(",", ":")
            )
    else:
        metric_json = ""
    conf_err = _validate_confidence(confidence)
    if conf_err:
        return conf_err
    # 百分制自评分由 write_memory 统一压缩（此处透传原始分数，避免压缩后的
    # 0-1 值被二次压缩）；合并分支需要 0-1 值做 min 比较，局部计算压缩值。
    compressed_conf = _compress_score(float(confidence))
    if compressed_conf == 0.0:
        # <60 低置信度经验不沉淀：返回提示而非抛异常——异常会触发学习轮
        # "拒绝→重试→超时"卡死（见 write_memory 的拒绝注释）。
        return (
            f"自评分 {confidence} 低于 60 分，低置信度经验不沉淀，本次未写入。"
            "如需沉淀请核对证据后在 60 分以上重新调用。"
        )
    scope_err = _validate_scope(scope)
    if scope_err:
        return scope_err
    layer_err = _validate_layer(layer)
    if layer_err:
        return layer_err
    field_err = _validate_field(field)
    if field_err:
        return field_err
    resolved_layer = _default_layer_for(category) if layer is None else layer.strip()

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."
    category_name = _normalize_category(category)
    category_dir = f"{memory_dir.rstrip('/')}/{category_name}"

    card_body = _render_card_body(
        task_goal, candidate_solution, metric_json, success_label,
        failure_type, failure_reason, reusable_lesson,
    )

    # ---- 标题撞名：自动加序号区分（不覆盖、不更新旧卡） ----
    # 重复标题写新卡（模型通常不知道卡已存在）；撞名不继承旧卡验证分——
    # 置信度按本次初始自评；确需更新旧卡请走 update_memory。
    # 内容近似不在此处理：由下方近似条目检测交还调用者总结并集。
    resolved_title = title.strip()
    if os.path.exists(f"{category_dir}/{resolved_title}"):
        suffix = 2
        while os.path.exists(f"{category_dir}/{resolved_title}-{suffix}"):
            suffix += 1
        resolved_title = f"{resolved_title}-{suffix}"
    chunk_path = f"{category_dir}/{resolved_title}"

    # ---- 冲突提示：同 task_goal 相反结论的旧卡片 ----
    # 不再自动降级（自评分压历史验证分不可靠）；矛盾交由使用时的失败反馈
    # （update_memory(result="failure")）自然消解，写卡仅提示人工核对。
    # 跨类别扫描：成功经验在 EXPERIENCE、失败卡在 FAILURE_CASES，
    # 同 task_goal 的相反结论天然跨类别——只扫本类别永远找不到，须互扫。
    conflict = _find_conflict_chunk(category_dir, task_goal, success_label)
    if conflict is None:
        other_dir = {
            "EXPERIENCE": "FAILURE_CASES",
            "FAILURE_CASES": "EXPERIENCE",
        }.get(category_name.upper())
        if other_dir:
            conflict = _find_conflict_chunk(
                f"{memory_dir.rstrip('/')}/{other_dir}",
                task_goal, success_label,
            )
    if conflict is not None:
        hint = (
            f"提示：存在相反结论旧卡 '{conflict['title']}'（success_label 相反），"
            "新卡片照常写入，请核对后再决定保留哪一条。"
        )
    else:
        hint = ""
    if metric_note:
        hint = (hint + "；" if hint else "") + metric_note

    # ---- 相似合并：高相似度冗余条目合并进旧条目 ----
    similar = _find_similar_chunk(memory_dir, category_dir, resolved_title, card_body)
    if similar is not None:
        old_card = _parse_card_body(similar["content"])
        # field 门控：不同字段的卡即使语义相近（同谱图同公式）也不合并——
        # 否则出现"标题/field 是 A 字段、正文是 B 字段"的错位卡。
        new_field = field.strip() if field else None
        try:
            with open(os.path.join(category_dir, similar["title"]), "r", encoding="utf-8") as _fp:
                old_field = _parse_meta_line(_fp.readline()).get("field")
        except OSError:
            old_field = None
        gate_ok = (
            old_card is not None
            and old_card.get("success_label") == success_label
            and (old_field == new_field or (not old_field and not new_field))
        )
        if gate_ok:
            # 交还模型总结并集：工具无 LLM 能力，自动二选一覆盖式合并会丢结论
            # （batch 多化合物场景已出现跨化合物污染：不同化合物结论互相覆盖、
            # 新卡整篇被旧卡丢弃）。改为本次不落盘，返回旧卡全文与明确指令，
            # 由模型总结两篇并集后 update_memory 写回；结论不同则独立成卡。
            return (
                f"检测到同字段近似条目 '{similar['title']}'"
                f"（field={new_field or old_field}，成功标签一致）。"
                f"本次调用未写入任何内容。请二选一处理：\n"
                f"1) 两卡结论可并存（同一化合物/同一方法论的不同证据）→ 调用 "
                f"update_memory(category='{category_name}', title='{similar['title']}', "
                f"content=<两篇结论的并集总结，沿用卡格式"
                f"（任务目标/候选方案/度量指标/成功标签/失败类型/失败原因/可复用经验），"
                f"两篇结论分条保留，禁止二选一覆盖>, "
                f"confidence=<min(旧卡,新卡) 置信度，保守取值，宁低勿高>) 写回。\n"
                f"2) 两卡结论不同（不同化合物/不同结论）→ 用带化合物名的独立标题重新调用 "
                f"write_experience_card 新建（本调用未写入）。\n"
                f"旧卡全文（含元信息，供总结参考）：\n{similar['content']}"
            )
        gate_reason = (
            "success_label 不同" if old_card is None
            or old_card.get("success_label") != success_label
            else "field 不同（同谱图不同字段的结论各自成卡）"
        )
        hint += (
            ("；" if hint else "")
            + f"提示：存在疑似近似条目 '{similar['title']}'"
            + f"（{gate_reason}），未自动合并。"
        )

    # ---- 常规写入（复用 write_memory 完整路径：mkdir/唯一标题/驱逐/索引） ----
    result = write_memory(
        category=category_name, title=resolved_title, content=card_body,
        confidence=confidence, scope=scope, layer=resolved_layer,
        field=(field.strip() if field else None),
        execute=execute,
    )
    return (hint + "；" + result) if hint else result


@terminal_tool()
@_memory_locked
def update_memory(
    category: MemoryCategory,
    content: Optional[str] = None,
    idx: Optional[int] = None,
    title: Optional[str] = None,
    confidence: Optional[float] = None,
    scope: Optional[str] = None,
    result: Optional[Literal["success", "failure", "unknown"]] = None,
    evidence: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """Update chunk content by derived index or exact title(file name).

    `content` 可选：不传（或与旧内容相同）时只做元信息更新；
    传了且与旧内容不同则视为修正旧结论。

    反馈接口：
    1. `confidence`（0-100 自评分）给定 → 显式设置（用户确认升降）；
    2. `result` 给定 → 反馈使用结果（三态）：
       - "success"：结论被验证；
       - "failure"：结论被证伪，evidence 必填（写明具体证据与出处）；
         拆卡纪律下一条卡一个可独立验证的结论，卡内任何断言被证伪
         即整卡 failure（evidence 指明错在哪）；
       - "unknown"：证据不足、暂无法判定；
       系统据此维护记忆状态，无需关注具体分数变化。
    `scope` replaces the previous scope when provided.

    Allowed category values:
    - IDENTITY: 智能体自身信息
    - PREFERENCES: 用户偏好信息
    - CONVERSATION: 历史对话信息
    - KNOWLEDGE: 知识层面的信息
    - EXPERIENCE: 经验层面的信息
    - REFLECTION: 反思总结信息
    - FAILURE_CASES: 失败案例（避免重复错误）
    """
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    category_err = _validate_component(category, "category")
    if category_err:
        return category_err

    if idx is None and title is None:
        return "Error: provide either idx or title."
    if idx is not None and idx < 1:
        return "Error: idx must be >= 1."
    if title is not None:
        title = _sanitize_title(title)
        title_err = _validate_component(title, "title")
        if title_err:
            return title_err

    if confidence is not None:
        conf_err = _validate_confidence(confidence)
        if conf_err:
            return conf_err
    if scope is not None:
        scope_err = _validate_scope(scope)
        if scope_err:
            return scope_err
    if result is not None and result not in {"success", "failure", "unknown"}:
        return (
            "Error: result must be one of: success, failure, unknown."
        )
    if result == "failure" and not (isinstance(evidence, str) and evidence.strip()):
        return (
            f"Error: result=\"{result}\" requires non-empty evidence (cite the concrete "
            "source — skill text / knowledge base / standard answer) so the "
            "disproval can be audited."
        )

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    category_name = _normalize_category(category)
    category_dir = f"{memory_dir.rstrip('/')}/{category_name}"

    qdir = shlex.quote(category_dir)
    exists_result = execute(
        "if [ ! -d " + qdir + " ]; then echo \"Error: Memory category not found: " + category_name + "\"; fi"
    )
    if exists_result:
        return exists_result

    resolved_title: Optional[str] = None
    if idx is not None:
        resolved_title = _resolve_chunk_file_by_idx(execute, category_dir, idx)
        if not resolved_title:
            return f"Error: chunk idx {idx} not found in category '{category_name}'."
    else:
        resolved_title = title.strip() if isinstance(title, str) else None

    assert resolved_title is not None
    chunk_path = f"{category_dir}/{resolved_title}"
    qpath = shlex.quote(chunk_path)
    missing_result = execute("if [ ! -f " + qpath + " ]; then echo \"Error: chunk not found.\"; fi")
    if missing_result:
        return missing_result

    # 读取旧元信息与旧内容，判定"显式修正/内容修正/反馈/复用"：
    # - 显式给定 confidence → 直接采用（用户确认升降）
    # - 内容实质变化（修正）→ 重置到删除线：新内容未经验证，不继承旧置信度
    # - result="failure"（有证据证伪）→ -FAILURE_CONFIDENCE_STEP，跌破删除线自动删除
    # - result="unknown"（归因不明）→ -UNKNOWN_CONFIDENCE_STEP，scope 追加"待复现"
    # - 内容未变（复用成功）→ 置信度微涨
    try:
        with open(chunk_path, "r", encoding="utf-8") as fp:
            old_meta = _parse_meta_line(fp.readline())
            old_content = fp.read()
    except OSError:
        old_meta = {"confidence": DEFAULT_CONFIDENCE, "scope": "",
                    "last_used": None, "used_count": 0}
        old_content = ""
    content_changed = (
        content is not None
        and old_content.strip() != content.strip()
    )
    old_conf = float(old_meta["confidence"])
    if confidence is not None:
        compressed_new = _compress_score(float(confidence))
        if compressed_new == 0.0:
            # <60 低置信度更新不落盘：旧卡原样保留（含元信息），返回提示
            # 而非抛异常——异常会触发学习轮"拒绝→重试→超时"卡死。
            return (
                f"自评分 {confidence} 低于 60 分，低置信度更新不落盘，"
                f"'{resolved_title}' 保持原样。如需下调请核对证据后在 60 分以上重新调用。"
            )
        new_confidence = compressed_new
    elif content_changed:
        new_confidence = EVICT_CONFIDENCE_THRESHOLD
    elif result == "failure":
        step = FAILURE_CONFIDENCE_STEP
        new_confidence = round(old_conf - step, 3)
        if new_confidence < DELETE_CONFIDENCE_THRESHOLD:
            # 证伪淘汰：明确证据否定且置信度跌破删除线 → 删除卡片，
            # 不再保留误导检索
            os.remove(chunk_path)
            _refresh_semantic_index(execute)
            return (
                f"Deleted chunk '{resolved_title}' in category '{category_name}' "
                f"(结论被反馈证伪, evidence: {evidence.strip()[:200]})."
            )
    elif result == "unknown":
        new_confidence = round(old_conf - UNKNOWN_CONFIDENCE_STEP, 3)
    else:
        new_confidence = round(min(1.0, old_conf + USAGE_CONFIDENCE_STEP), 3)
    new_scope = scope if scope is not None else old_meta["scope"]
    if result == "unknown":
        # 归因不明：scope 追加"待复现"（不覆盖已有 scope，已标过则跳过）
        if "待复现" not in new_scope:
            new_scope = (new_scope + "；待复现").strip("；")
    # update 本身即"被处理过"：复用刷新 last_used/used_count；修正只刷新 last_used
    new_last_used = time.time()
    new_used_count = int(old_meta["used_count"]) + (0 if content_changed else 1)
    content_with_meta = _format_meta_line(
        new_confidence, new_scope, new_last_used, new_used_count,
        old_meta.get("layer"), old_meta.get("created_at"), old_meta.get("field"),
    ) + (content if content is not None else old_content)

    _write_chunk_atomic(chunk_path, content_with_meta)
    _refresh_semantic_index(execute)
    note = (
        f"Updated chunk '{resolved_title}' in category '{category_name}' "
        f"(已更新, scope={new_scope or '-'})."
    )
    return note


@terminal_tool()
@_memory_locked
def delete_memory(
    category: MemoryCategory,
    idx: Optional[int] = None,
    title: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """Delete chunk by derived index or exact title(file name).

    Allowed category values:
    - IDENTITY: 智能体自身信息
    - PREFERENCES: 用户偏好信息
    - CONVERSATION: 历史对话信息
    - KNOWLEDGE: 知识层面的信息
    - EXPERIENCE: 经验层面的信息
    - REFLECTION: 反思总结信息
    - FAILURE_CASES: 失败案例（避免重复错误）
    """
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    category_err = _validate_component(category, "category")
    if category_err:
        return category_err

    if idx is None and title is None:
        return "Error: provide either idx or title."
    if idx is not None and idx < 1:
        return "Error: idx must be >= 1."
    if title is not None:
        title = _sanitize_title(title)
        title_err = _validate_component(title, "title")
        if title_err:
            return title_err

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    category_name = _normalize_category(category)
    category_dir = f"{memory_dir.rstrip('/')}/{category_name}"

    qdir = shlex.quote(category_dir)
    exists_result = execute(
        "if [ ! -d " + qdir + " ]; then echo \"Error: Memory category not found: " + category_name + "\"; fi"
    )
    if exists_result:
        return exists_result

    resolved_title: Optional[str] = None
    if idx is not None:
        resolved_title = _resolve_chunk_file_by_idx(execute, category_dir, idx)
        if not resolved_title:
            return f"Error: chunk idx {idx} not found in category '{category_name}'."
    else:
        resolved_title = title.strip() if isinstance(title, str) else None

    assert resolved_title is not None
    chunk_path = f"{category_dir}/{resolved_title}"
    qpath = shlex.quote(chunk_path)

    delete_command = (
        "if [ ! -f "
        + qpath
        + " ]; then "
        + "echo \"Error: chunk not found.\"; "
        + "else rm "
        + qpath
        + "; echo \"Deleted chunk: "
        + resolved_title.replace('"', "")
        + "\"; fi"
    )
    delete_result = execute(delete_command)
    _refresh_semantic_index(execute)
    return delete_result


@terminal_tool()
def search_memory(
    keyword: str,
    category: Optional[MemoryCategory] = None,
    search_field: Literal["title", "content", "both"] = "both",
    layer: Optional[str] = None,
    field: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """Search chunks by keyword in title, content, or both.

    Allowed category values (when category is provided):
    - IDENTITY: 智能体自身信息
    - PREFERENCES: 用户偏好信息
    - CONVERSATION: 历史对话信息
    - KNOWLEDGE: 知识层面的信息
    - EXPERIENCE: 经验层面的信息
    - REFLECTION: 反思总结信息
    - FAILURE_CASES: 失败案例（避免重复错误）

    `layer` (功能分层, 可选): strategy/long-term/failure/short-term。
    给定后只返回该层匹配的记忆。
    `field` (结论主题标签, 可选): 只返回该 field 精确匹配的记忆
    （如 molecular_formula/mother_core/substituent_count/substituent_position/smiles）。
    """
    if kwargs.get("memory_root") is not None and kwargs.get("read_only") is True:
        from .memory_store import search_memory as readonly_search
        return json.dumps(readonly_search(kwargs["memory_root"],keyword,category,search_field,layer,field),ensure_ascii=False)
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    if not isinstance(keyword, str) or not keyword.strip():
        return "Error: keyword cannot be empty."
    if search_field not in {"title", "content", "both"}:
        return "Error: search_field must be one of: title, content, both."

    layer_err = _validate_layer(layer)
    if layer_err:
        return layer_err
    field_err = _validate_field(field)
    if field_err:
        return field_err

    if category is not None:
        category_err = _validate_component(category, "category")
        if category_err:
            return category_err
        allowed_err = _validate_allowed_category(category)
        if allowed_err:
            return allowed_err

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    qmem = shlex.quote(memory_dir)
    qkw = shlex.quote(keyword)
    qfield = shlex.quote(search_field)
    qlayer = shlex.quote(layer) if layer else ""
    qmfield = shlex.quote(field) if field else ""

    if category is None:
        target_selector = "find \"$mem\" -mindepth 1 -maxdepth 1 -type d ! -name \"_index\" | LC_ALL=C sort"
    else:
        target_dir = shlex.quote(f"{memory_dir.rstrip('/')}/{category.strip()}")
        target_selector = f"printf '%s\\n' {target_dir}"

    script = (
        "mem="
        + qmem
        + "; kw="
        + qkw
        + "; field="
        + qfield
        + "; layer="
        + (qlayer if qlayer else '""')
        + "; mfield="
        + (qmfield if qmfield else '""')
        + "; "
        + "if [ ! -d \"$mem\" ]; then echo \"Error: MEMORY directory not found.\"; exit 0; fi; "
        + "matched=0; "
        + "while IFS= read -r catdir; do "
        + "[ -z \"$catdir\" ] && continue; "
        + "[ ! -d \"$catdir\" ] && continue; "
        + "catname=$(basename \"$catdir\"); idx=1; "
        + "while IFS= read -r f; do "
        + "title=$(basename \"$f\"); hit=0; "
        + "if [ \"$field\" = \"title\" ] || [ \"$field\" = \"both\" ]; then "
        + "printf '%s\\n' \"$title\" | grep -Fqi -- \"$kw\" && hit=1; "
        + "fi; "
        + "if [ $hit -eq 0 ] && { [ \"$field\" = \"content\" ] || [ \"$field\" = \"both\" ]; }; then "
        + "grep -Fqi -- \"$kw\" \"$f\" && hit=1; "
        + "fi; "
        + "if [ $hit -eq 1 ] && [ -n \"$layer\" ]; then head -n 1 \"$f\" | grep -Fq \"\\\"layer\\\": \\\"$layer\\\"\" || hit=0; fi; "
        + "if [ $hit -eq 1 ] && [ -n \"$mfield\" ]; then head -n 1 \"$f\" | grep -Fq \"\\\"field\\\": \\\"$mfield\\\"\" || hit=0; fi; "
        + "if [ $hit -eq 1 ]; then echo \"[$catname] ${idx}: $title\"; echo \"HIT_PATH=$f\"; matched=1; fi; "
        + "idx=$((idx+1)); "
        + "done < <(find \"$catdir\" -mindepth 1 -maxdepth 1 -type f | LC_ALL=C sort); "
        + "done < <("
        + target_selector
        + "); "
        + "if [ $matched -eq 0 ]; then echo \"No chunks found.\"; fi"
    )

    result = execute("bash -lc " + shlex.quote(script))
    if result:
        # 命中即复用：对每个命中文件刷新使用痕迹（不涨分），然后从返回中去掉标记行
        for line in result.splitlines():
            if line.startswith("HIT_PATH="):
                touch_memory_usage(line[len("HIT_PATH="):], use=True)
        result = "\n".join(
            line for line in result.splitlines() if not line.startswith("HIT_PATH=")
        )
    return result


@terminal_tool()
def list_memory(**kwargs: Any) -> str:
    """List all category directories and chunk titles (file names)."""
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    qmem = shlex.quote(memory_dir)
    command = (
        "bash -lc "
        + shlex.quote(
            "mem=$1; "
            "if [ ! -d \"$mem\" ]; then echo \"Error: MEMORY directory not found.\"; exit 0; fi; "
            "cat_count=$(find \"$mem\" -mindepth 1 -maxdepth 1 -type d ! -name \"_index\" | wc -l | tr -d ' '); "
            "if [ \"$cat_count\" = \"0\" ]; then echo \"No memory categories found.\"; exit 0; fi; "
            "while IFS= read -r catdir; do "
            "catname=$(basename \"$catdir\"); "
            "echo \"[$catname]\"; "
            "idx=1; "
            "file_count=$(find \"$catdir\" -mindepth 1 -maxdepth 1 -type f | wc -l | tr -d ' '); "
            "if [ \"$file_count\" = \"0\" ]; then echo \"  (empty)\"; echo; continue; fi; "
            "while IFS= read -r f; do "
            "title=$(basename \"$f\"); "
            "echo \"  ${idx}: ${title}\"; "
            "idx=$((idx+1)); "
            "done < <(find \"$catdir\" -mindepth 1 -maxdepth 1 -type f | LC_ALL=C sort); "
            "echo; "
            "done < <(find \"$mem\" -mindepth 1 -maxdepth 1 -type d ! -name \"_index\" | LC_ALL=C sort)"
        )
        + f" -- {qmem}"
    )

    return execute(command)
