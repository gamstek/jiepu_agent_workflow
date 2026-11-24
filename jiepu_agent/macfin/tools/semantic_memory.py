"""
语义记忆检索（向量 RAG）— 关键词检索 search_memory 的语义补充

- build_memory_index(): 批量编码 $MEMORY 下全部记忆块内容，保存到 $MEMORY/_index/
- semantic_search_memory(query, k): 编码查询 → 与索引余弦相似度 → Top-k 返回
- rebuild_memory_index(): 工具版索引重建（Agent 写/改/删记忆后调用）

模型：本地 Qwen3-Embedding-4B（专用 embedding 模型，
/NAS/HuggingFaceModels/Qwen3-Embedding-4B，可用 MACFIN_EMBED_MODEL 覆盖）。
按官方约定：query 加 "Instruct: ...\nQuery: " 前缀，文档端不加；last-token pooling。
首次加载模型较慢，句柄进程内缓存。
"""
import functools
import json
import os
import shlex
import threading
from typing import Any, List, Optional

from .terminal_binding import get_executor_from_kwargs, terminal_tool

# 记忆目录写操作全局锁（进程内 RLock）：
# batch 并发会话与 web 多会话都在同一 web 服务进程内写记忆，必须串行化
# 撞名加序号（exists 检查+写入非原子）、相似合并（读改写）、驱逐、索引重建等
# 读-改-写路径。memory.py 的写工具从本模块 import 使用（memory.py 已依赖本模块，
# 无循环导入）。跨进程（多个 web 进程写同一目录）不受保护——原子写保证最坏
# 情况是丢卡而非文件损坏。
MEMORY_IO_LOCK = threading.RLock()


def _memory_locked(func):
    """与 memory.py 同款写锁装饰器（各自定义一份，避免循环 import）。"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with MEMORY_IO_LOCK:
            return func(*args, **kwargs)
    return wrapper


INDEX_DIRNAME = "_index"
VECTORS_FILENAME = "vectors.npy"
CHUNKS_FILENAME = "chunks.json"

# 模型单例（进程内缓存，避免每次搜索都加载）
_MODEL = None
_TOKENIZER = None

DEFAULT_EMBED_MODEL = "/NAS/HuggingFaceModels/Qwen3-Embedding-4B"
# 本地 fallback 搜索路径（NAS 未挂载时可把模型放到这些位置）
FALLBACK_EMBED_PATHS = [
    "/root/gamstek/agent/models/Qwen3-Embedding-4B",
    os.path.join(os.path.expanduser("~"), "models", "Qwen3-Embedding-4B"),
]


def _resolve_embed_model_path() -> str:
    """解析 embedding 模型路径。

    优先级: MACFIN_EMBED_MODEL 环境变量 > 默认 NAS 路径 > 本地 fallback 路径。
    全部缺失时抛清晰错误（工具层会捕获并转为友好提示，不影响会话）。
    """
    env = os.environ.get("MACFIN_EMBED_MODEL")
    if env:
        return env
    for p in [DEFAULT_EMBED_MODEL] + FALLBACK_EMBED_PATHS:
        if os.path.isdir(p):
            return p
    raise FileNotFoundError(
        f"Embedding 模型未找到。已检查: {DEFAULT_EMBED_MODEL}, "
        f"{', '.join(FALLBACK_EMBED_PATHS)}。"
        "请设置环境变量 MACFIN_EMBED_MODEL 指向本地模型目录 "
        "(例如下载 BAAI/bge-small-zh-v1.5 放到上述路径)，或传 HF repo id。"
        "注意: 换用非 Qwen3-Embedding 系模型时，需同步调整 _embed_texts 的 pooling 方式。"
    )


def _get_memory_dir(execute: Any) -> Optional[str]:
    result = execute("echo ${MEMORY:-}")
    value = (result or "").strip()
    return value if value else None


QUERY_INSTRUCTION = "Instruct: 给定任务检索相关文档\nQuery: "


def _load_model():
    """懒加载 Qwen3-Embedding-4B（专用 embedding 模型）。"""
    global _MODEL, _TOKENIZER
    if _MODEL is not None:
        return _MODEL, _TOKENIZER

    import torch
    from transformers import AutoModel, AutoTokenizer

    model_path = _resolve_embed_model_path()
    # 显式指定（MACFIN_EMBED_DEVICE）优先，否则自动选一张空闲 GPU
    # （cuda:0 可能被训练/推理进程占用，device_map="auto" 会跨卡分片导致
    #  forward 报 "Expected all tensors to be on the same device"）
    device = os.environ.get("MACFIN_EMBED_DEVICE") or _pick_free_device()
    device_map = None if device == "cpu" else {"": device}

    if os.path.isdir(model_path):
        # 本地目录：禁止访问 hub，避免绝对路径被误解析为 repo id
        tokenizer = AutoTokenizer.from_pretrained(
            model_path, local_files_only=True, trust_remote_code=True
        )
        model = AutoModel.from_pretrained(
            model_path, torch_dtype=torch.float16, device_map=device_map,
            local_files_only=True, trust_remote_code=True,
        )
    else:
        # 非目录: 视为 HF repo id（如 MACFIN_EMBED_MODEL=BAAI/bge-small-zh-v1.5）
        tokenizer = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
        model = AutoModel.from_pretrained(
            model_path, torch_dtype=torch.float16, device_map=device_map,
            trust_remote_code=True,
        )
    model.eval()
    if torch.cuda.is_available() and device != "cpu":
        model = model.to(device)
    _MODEL, _TOKENIZER = model, tokenizer
    return model, tokenizer


def _pick_free_device() -> str:
    """自动选择空闲 GPU（需 >= 16GB 空闲显存），没有则退回 CPU。

    训练/推理进程常占满 cuda:0，固定默认卡会 OOM 或跨卡分片报错；
    按实际空闲显存挑一张卡，最稳。
    """
    try:
        import torch
        if not torch.cuda.is_available():
            return "cpu"
        best = ("cpu", 0)
        for i in range(torch.cuda.device_count()):
            free, _ = torch.cuda.mem_get_info(i)
            if free > best[1]:
                best = (f"cuda:{i}", free)
        return best[0] if best[1] >= 16 * 1024 ** 3 else "cpu"
    except Exception:
        return "cpu"


def _embed_texts(texts: List[str], batch: int = 64, max_len: int = 256,
                 is_query: bool = False) -> "np.ndarray":
    """批量编码，last-token pooling（Qwen3-Embedding 官方约定）。

    query 端加 "Instruct: ...\nQuery: " 前缀，文档端不加。
    """
    import numpy as np
    import torch

    model, tokenizer = _load_model()
    if is_query:
        texts = [QUERY_INSTRUCTION + t for t in texts]
    embeddings = []
    for i in range(0, len(texts), batch):
        chunk_texts = texts[i:i + batch]
        inputs = tokenizer(
            chunk_texts, padding=True, truncation=True,
            max_length=max_len, return_tensors="pt",
        )
        inputs = {k: v.to(model.device) for k, v in inputs.items()}
        with torch.no_grad():
            outputs = model(**inputs)
        pooled = outputs.last_hidden_state[:, -1, :].float().cpu().numpy()
        embeddings.append(pooled)
    return np.concatenate(embeddings, axis=0)


def _collect_chunks(memory_root: str) -> List[dict]:
    """收集 $MEMORY 下全部记忆块（跳过 _index 目录）。"""
    chunks: List[dict] = []
    if not os.path.isdir(memory_root):
        return chunks
    for category in sorted(os.listdir(memory_root)):
        category_dir = os.path.join(memory_root, category)
        if category == INDEX_DIRNAME or not os.path.isdir(category_dir):
            continue
        for title in sorted(os.listdir(category_dir)):
            path = os.path.join(category_dir, title)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, "r", encoding="utf-8") as fp:
                    content = fp.read().strip()
            except OSError:
                continue
            chunks.append({"category": category, "title": title, "content": content})
    return chunks


def _index_text(chunk: dict) -> str:
    """提取用于编码的文本：去元信息头，优先"语义描述"（表达式公式符号语义弱）。

    Factor 类记忆格式: 元信息头 + "因子表达式: ..." + "语义描述: ..."
    公式是符号串，embedding 噪声大；描述才是语义主体，避免被 max_len 截断。
    标题为无意义 ID（如 gen_000002_xxx）时丢弃，避免污染向量。
    """
    import re
    content = chunk["content"]
    if content.startswith("#MACFIN_META "):
        content = content.split("\n", 1)[1] if "\n" in content else ""
    if "语义描述:" in content:
        content = content.split("语义描述:", 1)[1].strip()
    title = chunk["title"] if re.search(r"[一-鿿]", chunk["title"]) else ""
    return (title + " " + content).strip() or chunk["title"]


@terminal_tool()
@_memory_locked
def rebuild_memory_index(**kwargs: Any) -> str:
    """重建语义索引（内部维护函数，写入/修改/删除记忆后自动调用）。"""
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    chunks = _collect_chunks(memory_dir)
    if not chunks:
        return "No memory chunks found; nothing to index."

    try:
        vectors = _embed_texts([_index_text(c) for c in chunks])
    except Exception as exc:
        return f"Error: embedding failed: {exc}"

    index_dir = os.path.join(memory_dir, INDEX_DIRNAME)
    os.makedirs(index_dir, exist_ok=True)
    np_vectors_path = os.path.join(index_dir, VECTORS_FILENAME)
    chunks_path = os.path.join(index_dir, CHUNKS_FILENAME)
    import numpy as np
    np.save(np_vectors_path, vectors.astype(np.float16))
    with open(chunks_path, "w", encoding="utf-8") as fp:
        json.dump(chunks, fp, ensure_ascii=False, indent=1)

    return f"Index rebuilt: {len(chunks)} chunks"


def _chunk_layer(content: str) -> Optional[str]:
    """从 chunk 原文首行 META 提取 layer（延迟 import json 避免顶层循环依赖）。"""
    if not content.startswith("#MACFIN_META "):
        return None
    try:
        import json as _json
        meta = _json.loads(content.split("\n", 1)[0][len("#MACFIN_META "):].strip())
        return meta.get("layer")
    except Exception:
        return None


def _chunk_field(content: str) -> Optional[str]:
    """从 chunk 原文首行 META 提取 field（结论主题标签）。"""
    if not content.startswith("#MACFIN_META "):
        return None
    try:
        import json as _json
        meta = _json.loads(content.split("\n", 1)[0][len("#MACFIN_META "):].strip())
        return meta.get("field")
    except Exception:
        return None


_LAYER_ALLOWED_SEM = {"strategy", "long-term", "failure", "short-term"}


@terminal_tool()
def semantic_search_memory(
    query: str,
    k: int = 5,
    min_score: float = 0.0,
    layer: Optional[str] = None,
    field: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """语义检索记忆，返回与查询最相关的条目。

    索引由系统自动维护，无需手动管理。

    `layer` (功能分层, 可选): strategy/long-term/failure/short-term。
    给定后只在指定层内检索。
    `field` (结论主题标签, 可选): 只返回该 field 精确匹配的记忆
    （如 molecular_formula/mother_core/substituent_count/substituent_position/smiles）。
    """
    if kwargs.get("memory_root") is not None and kwargs.get("read_only") is True:
        from .memory_store import semantic_search
        try:
            # Workflow read-side never downloads model weights implicitly.
            if not os.path.isdir(_resolve_embed_model_path()):
                return json.dumps(dict(status="unavailable",hits=[],reason="未配置本地embedding模型；不自动下载"),ensure_ascii=False)
            return json.dumps(semantic_search(kwargs["memory_root"],query,k,_embed_texts,min_score,layer,field),ensure_ascii=False)
        except Exception as exc:
            return json.dumps(dict(status="unavailable",hits=[],reason=f"{type(exc).__name__}: {exc}"),ensure_ascii=False)
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    if layer is not None and layer.strip() not in _LAYER_ALLOWED_SEM:
        allowed = ", ".join(sorted(_LAYER_ALLOWED_SEM))
        return f"Error: unsupported layer. Allowed layers are: {allowed}."
    layer = layer.strip() if isinstance(layer, str) and layer.strip() else None
    if field is not None and (not isinstance(field, str) or not field.strip() or len(field.strip()) > 50):
        return "Error: field must be a non-empty string (max 50 chars)."
    field = field.strip() if isinstance(field, str) and field.strip() else None

    memory_dir = _get_memory_dir(execute)
    if not memory_dir:
        return "Error: MEMORY environment variable not set."

    index_dir = os.path.join(memory_dir, INDEX_DIRNAME)
    vectors_path = os.path.join(index_dir, VECTORS_FILENAME)
    chunks_path = os.path.join(index_dir, CHUNKS_FILENAME)
    if not (os.path.exists(vectors_path) and os.path.exists(chunks_path)):
        # 索引缺失（如外部删除）时自动重建，检索调用无需感知索引机制
        rebuild_result = rebuild_memory_index(execute=execute)
        if rebuild_result.startswith("Error"):
            return rebuild_result

    import numpy as np
    vectors = np.load(vectors_path).astype(np.float32)  # (N, D)
    with open(chunks_path, "r", encoding="utf-8") as fp:
        chunks = json.load(fp)

    if layer is not None:
        keep = [i for i, c in enumerate(chunks) if _chunk_layer(c["content"]) == layer]
        if not keep:
            return f"No semantic hits: no chunks with layer '{layer}'."
        vectors = vectors[keep]
        chunks = [chunks[i] for i in keep]
    if field is not None:
        keep = [i for i, c in enumerate(chunks) if _chunk_field(c["content"]) == field]
        if not keep:
            return f"No semantic hits: no chunks with field '{field}'."
        vectors = vectors[keep]
        chunks = [chunks[i] for i in keep]

    try:
        query_vec = _embed_texts([query], is_query=True)[0]
    except Exception as exc:
        return f"Error: query embedding failed: {exc}"

    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms < 1e-12] = 1.0
    qn = np.linalg.norm(query_vec) or 1.0
    scores = (vectors / norms) @ (query_vec / qn)

    top_idx = np.argsort(-scores)[: max(1, int(k))]
    # 命中即复用：刷新对应记忆文件的时间戳/置信度增益（延迟导入避免循环引用）
    try:
        from .memory import touch_memory_usage
        for i in top_idx:
            if float(scores[i]) < min_score:
                continue
            touch_memory_usage(
                os.path.join(memory_dir, chunks[i]["category"], chunks[i]["title"]),
                use=True,
            )
    except Exception:
        pass
    lines = [f"语义检索结果（查询: {query}）:"]
    for rank, i in enumerate(top_idx, start=1):
        score = float(scores[i])
        if score < min_score:
            continue
        chunk = chunks[i]
        raw = chunk["content"]
        if raw.startswith("#MACFIN_META "):
            raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        snippet = raw.replace("\n", " ")[:120]
        lines.append(
            f"[{rank}] {chunk['category']}/{chunk['title']}\n"
            f"      {snippet}"
        )
    if len(lines) == 1:
        return f"未找到足够相关的结果（查询: {query}）"
    return "\n".join(lines)
