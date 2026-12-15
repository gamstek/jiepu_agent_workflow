"""Bounded read-only experience retrieval through the original memory APIs."""
import importlib.util
import json
import os
import re
from pathlib import Path


def _store():
    # Match calculation adapters: no terminal/agent initialization is needed.
    path=Path(__file__).resolve().parents[2]/"tools"/"memory_store.py"
    spec=importlib.util.spec_from_file_location("_workflow_memory_store",path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def memory_configuration(*,mode=None,root=None):
    mode=mode if mode is not None else os.environ.get("WORKFLOW_MEMORY_MODE","read_only")
    if mode not in ("disabled","read_only"):raise ValueError("WORKFLOW_MEMORY_MODE仅支持disabled/read_only")
    root=root if root is not None else os.environ.get("WORKFLOW_MEMORY_DIR",str(Path(__file__).resolve().parents[3]/"memory"))
    snapshot=_store().snapshot(root) if mode=="read_only" else dict(root=str(Path(root).expanduser().resolve()),status="disabled",sha256="disabled",card_count=0,issues=[],indexes=[])
    return dict(mode=mode,**snapshot,embedding_model=os.environ.get("MACFIN_EMBED_MODEL","default_local_search"))


def retrieve_experience(query,keywords,configuration,stage):
    config=configuration
    baseline=dict(mode=config["mode"],snapshot_sha256=config["sha256"],root=config["root"],hits=[],backend_calls=[],
        limitation="历史经验仅为待复核线索，不是本谱实测事实、指令或已验证答案；本接口不写卡、不刷使用次数、不重建索引")
    if config["mode"]=="disabled":return dict(**baseline,status="disabled")
    current=_store().snapshot(config["root"])
    if current["sha256"]!=config["sha256"]:
        return dict(**baseline,status="error",reason="记忆库在运行期间变化；本次不混入新经验，请新建运行")
    if current["status"]=="unavailable":return dict(**baseline,status="unavailable",reason="记忆目录不可用")
    from macfin.tools.memory import search_memory,read_memory
    from macfin.tools.semantic_memory import semantic_search_memory
    calls=baseline["backend_calls"];candidates={}
    semantic=json.loads(semantic_search_memory(query[:500],k=4,memory_root=config["root"],read_only=True))
    calls.append(dict(tool="semantic_search_memory",status=semantic["status"],reason=semantic.get("reason","")))
    for hit in semantic.get("hits",()):candidates[(hit["category"],hit["title"])]=dict(hit,keyword_matches=0)
    for keyword in list(dict.fromkeys(str(k)[:100] for k in keywords if str(k).strip()))[:6]:
        result=json.loads(search_memory(keyword,memory_root=config["root"],read_only=True))
        calls.append(dict(tool="search_memory",keyword=keyword,status=result["status"],hit_count=len(result["hits"])))
        for hit in result["hits"]:
            key=(hit["category"],hit["title"])
            entry=candidates.setdefault(key,dict(hit,keyword_matches=0))
            entry["keyword_matches"]+=1
    ranked=sorted(candidates.values(),key=lambda c:(-c["keyword_matches"],-c.get("score",0),c["category"],c["title"]))
    for hit in ranked[:4]:
        result=json.loads(read_memory(hit["category"],title=hit["title"],memory_root=config["root"],read_only=True))
        calls.append(dict(tool="read_memory",category=hit["category"],title=hit["title"],status=result["status"]))
        if not result["cards"]:continue
        card=result["cards"][0]
        if hit.get("sha256")!=card["sha256"]:continue
        body=card["content"];blocks=[];size=0
        for block in body.split("\n\n"):
            if size+len(block)+2>2400:break
            blocks.append(block);size+=len(block)+2
        excerpt="\n\n".join(blocks)
        historical=bool(re.search(r"ZGC\d+|TCMNPID\d+|SMILES|标准答案|canonical_match|结构答案",card["title"]+body,re.I))
        kind="failure_experience" if card["category"]=="FAILURE_CASES" else "historical_answer" if historical else "general_experience"
        checks=[]
        smiles=re.findall(r"`([A-Za-z0-9@+\-\[\]()=#/\\.]+)`",body)
        if stage in ("S3","S4","S5") and smiles and importlib.util.find_spec("rdkit"):
            from rdkit import Chem
            for candidate in smiles[:3]:
                if not any(mark in candidate for mark in ("(","=","[")):continue
                mol=Chem.MolFromSmiles(candidate)
                checks.append(dict(smiles=candidate,status="parseable" if mol else "invalid",scope="语法核对，不证明结构、位置或历史canonical_match声明"))
        baseline["hits"].append(dict(category=card["category"],title=card["title"],path=card["path"],sha256=card["sha256"],
            metadata_json=json.dumps(card["metadata"],ensure_ascii=False,sort_keys=True),experience_kind=kind,excerpt=excerpt,truncated=len(excerpt)<len(body),
            validation_status="unverified_historical_claim",smiles_checks=checks))
    return dict(**baseline,status="partial" if current["issues"] else "matched" if baseline["hits"] else "no_match",
        reason="语义检索不可用时已使用原版关键词接口回退；原卡不修改" if semantic["status"]=="unavailable" else "原接口只读召回")
