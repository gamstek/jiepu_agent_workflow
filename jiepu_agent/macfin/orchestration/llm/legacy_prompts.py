"""Read original analysis prompts as data, without importing legacy agents."""
import ast
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from ..core.schemas import Stage

ROOT=Path(__file__).resolve().parents[3]
LEGACY_FILES=("main_multi_agent.py","config/default_sub_agents.json","AGENT.md","macfin/agents/tool_agent.py")


@lru_cache(maxsize=6)
def original_analysis(stage):
    specs=json.loads((ROOT/"config/default_sub_agents.json").read_text(encoding="utf-8"))
    names={Stage.FORMULA:("spectrum_agent",),Stage.SCAFFOLD:("fragment_agent",),
        Stage.MODIFICATION:("fragment_agent",),Stage.ASSEMBLY:("denovo_agent",),
        Stage.RETRIEVAL:("retrieval_agent",)}.get(stage,())
    result=[dict(name="original-"+name,source="config/default_sub_agents.json#"+name,text=next(s["prompt"] for s in specs if s["name"]==name)) for name in names]
    if stage in (Stage.SCAFFOLD,Stage.MODIFICATION,Stage.REPORT):
        tree=ast.parse((ROOT/"main_multi_agent.py").read_text(encoding="utf-8"))
        node=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="SKELETON_CLASS_CHEATSHEET" for t in n.targets))
        text=ast.literal_eval(node.value)
        if not isinstance(text,str):raise ValueError("原版母核判别链必须是字符串常量")
        result.append(dict(name="original-skeleton-chain",source="main_multi_agent.py#SKELETON_CLASS_CHEATSHEET",text=text))
    return tuple(result)


def original_manifest(stage):
    return [dict(name=r["name"],source=r["source"],text="原文已注入系统提示词（不在上下文重复）",
        verbatim=True,characters=len(r["text"]),sha256=hashlib.sha256(r["text"].encode()).hexdigest()) for r in original_analysis(stage)]
