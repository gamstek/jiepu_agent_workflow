"""Shared, terminal-free read side of the existing directory/card memory store.

This path never touches usage metadata, rebuilds an index, or writes a card.
Legacy tools can select it with memory_root=...; workflow uses those same APIs.
"""
import hashlib
import json
from pathlib import Path

CATEGORIES=("EXPERIENCE","FAILURE_CASES","KNOWLEDGE","REFLECTION")
MAX_FILES=4000
MAX_FILE_BYTES=262144
MAX_TOTAL_BYTES=32*1024*1024


def scan(memory_root):
    root=Path(memory_root).expanduser().resolve()
    cards=[];issues=[];total=0
    if not root.is_dir():return cards,["记忆目录不存在"]
    for category in CATEGORIES:
        folder=root/category
        if not folder.is_dir() or folder.is_symlink():continue
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.is_symlink():continue
            if not path.resolve().is_relative_to(root):continue
            if len(cards)>=MAX_FILES:
                issues.append("达到记忆文件数量预算");return cards,issues
            try:
                size=path.stat().st_size
                if size>MAX_FILE_BYTES:
                    issues.append(f"{category}/{path.name}: 文件超过读取预算");continue
                total+=size
                if total>MAX_TOTAL_BYTES:
                    issues.append("达到记忆总读取预算");return cards,issues
                raw=path.read_bytes();text=raw.decode("utf-8-sig").replace("\r\n","\n").replace("\r","\n")
                meta={}
                if text.startswith("#MACFIN_META "):
                    head,_,text=text.partition("\n")
                    try:meta=json.loads(head.removeprefix("#MACFIN_META "))
                    except ValueError:issues.append(f"{category}/{path.name}: 元信息无法解析")
                    if not isinstance(meta,dict):meta={}
                cards.append(dict(category=category,title=path.name,path=str(path.resolve()),
                    sha256=hashlib.sha256(raw).hexdigest(),metadata=meta,content=text.strip()))
            except (OSError,UnicodeError) as exc:issues.append(f"{category}/{path.name}: {type(exc).__name__}")
    return cards,issues


def snapshot(memory_root):
    root=Path(memory_root).expanduser().resolve();cards,issues=scan(root)
    digest=hashlib.sha256()
    for c in cards:digest.update((c["category"]+"/"+c["title"]+":"+c["sha256"]).encode())
    indexes=[]
    for name in ("chunks.json","vectors.npy"):
        path=root/"_index"/name
        if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root) and path.stat().st_size<=64*1024*1024:
            value=hashlib.sha256(path.read_bytes()).hexdigest();indexes.append(dict(name=name,sha256=value));digest.update(value.encode())
    digest.update(json.dumps(issues,ensure_ascii=False).encode())
    return dict(root=str(root),sha256=digest.hexdigest(),card_count=len(cards),indexes=indexes,
        status="unavailable" if not root.is_dir() else "partial" if issues else "available",issues=issues)


def search_memory(memory_root,keyword,category=None,search_field="both",layer=None,field=None):
    if category is not None and category not in CATEGORIES:raise ValueError("只读经验入口不支持该类别")
    if not isinstance(keyword,str) or not keyword.strip():raise ValueError("keyword不能为空")
    if search_field not in ("title","content","both"):raise ValueError("无效search_field")
    cards,issues=scan(memory_root);hits=[];needle=keyword.casefold()
    for c in cards:
        if category and c["category"]!=category:continue
        if layer and c["metadata"].get("layer")!=layer:continue
        if field and c["metadata"].get("field")!=field:continue
        haystack=c["title"] if search_field=="title" else c["content"] if search_field=="content" else c["title"]+"\n"+c["content"]
        if needle in haystack.casefold():hits.append({k:v for k,v in c.items() if k!="content"})
    return dict(status="partial" if issues else "matched" if hits else "no_match",hits=hits,issues=issues)


def read_memory(memory_root,category,idx=None,title=None):
    if category not in CATEGORIES:raise ValueError("只读经验入口不支持该类别")
    if idx is not None and title is not None:raise ValueError("idx和title不能同时提供")
    cards,issues=scan(memory_root);cards=[c for c in cards if c["category"]==category]
    if idx is not None:cards=cards[idx-1:idx] if idx>=1 else []
    if title is not None:cards=[c for c in cards if c["title"]==title]
    return dict(status="partial" if issues else "matched" if cards else "no_match",cards=cards,issues=issues)


def semantic_search(memory_root,query,k,embedder,min_score=0,layer=None,field=None):
    """Read the legacy chunks.json/vectors.npy index, without rebuilding it."""
    import numpy as np
    root=Path(memory_root).expanduser().resolve()
    files=[root/"_index"/name for name in ("chunks.json","vectors.npy")]
    if any(not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root) or p.stat().st_size>64*1024*1024 for p in files):
        return dict(status="unavailable",hits=[],reason="只读语义索引缺失或超出支持范围，不自动重建")
    chunks=json.loads(files[0].read_text(encoding="utf-8"));vectors=np.load(files[1],allow_pickle=False).astype(np.float32)
    if not isinstance(chunks,list) or vectors.ndim!=2 or len(chunks)!=len(vectors):
        raise ValueError("语义索引记录与向量不一致")
    if not len(chunks):return dict(status="no_match",hits=[])
    live,_=scan(root);by_key={(c["category"],c["title"]):c for c in live}
    # Reject stale indexed bodies: similarities must describe the actual card.
    valid=[]
    for i,c in enumerate(chunks):
        key=(c.get("category"),c.get("title"));card=by_key.get(key)
        if not card:continue
        body=c.get("content","").replace("\r\n","\n").replace("\r","\n")
        if body.startswith("#MACFIN_META "):body=body.partition("\n")[2]
        if body.strip()!=card["content"]:continue
        if layer and card["metadata"].get("layer")!=layer:continue
        if field and card["metadata"].get("field")!=field:continue
        valid.append((i,card))
    if not valid:return dict(status="unavailable",hits=[],reason="语义索引没有与当前卡片一致的记录")
    q=np.asarray(embedder([query],is_query=True)[0],dtype=np.float32)
    if q.ndim!=1 or q.shape[0]!=vectors.shape[1] or not np.isfinite(q).all() or not np.isfinite(vectors).all():
        raise ValueError("语义向量维度不一致或存在非有限值")
    scores=(vectors/np.maximum(np.linalg.norm(vectors,axis=1,keepdims=True),1e-12))@(q/max(float(np.linalg.norm(q)),1e-12))
    ranked=sorted(valid,key=lambda r:float(scores[r[0]]),reverse=True)[:max(1,min(int(k),20))]
    hits=[dict(category=c["category"],title=c["title"],sha256=c["sha256"],score=float(scores[i])) for i,c in ranked if scores[i]>=min_score]
    return dict(status="matched" if hits else "no_match",hits=hits)
