"""Original memory API reuse, fallback, provenance and checkpoint boundaries."""
import json
from pathlib import Path

import pytest

from macfin.orchestration.llm.experience import memory_configuration,retrieve_experience,_store
from test_real_integration import ModelTransport,service,spectrum


def memory(tmp_path):
    root=tmp_path/"memory";(root/"EXPERIENCE").mkdir(parents=True)
    path=root/"EXPERIENCE"/"ZGC0119-historical-card"
    path.write_text('#MACFIN_META {"confidence":0.7,"layer":"long-term","used_count":2}\n'
        'ZGC0119-204060 C15H10O4 历史结构答案；成功标签不是本次验证。\n\n候选必须结合当前谱图重新核对。',encoding="utf-8")
    return root,path


def test_original_read_apis_are_readonly_and_semantic_failure_falls_back(tmp_path,monkeypatch):
    root,path=memory(tmp_path);monkeypatch.setenv("MACFIN_EMBED_MODEL",str(tmp_path/"missing-model"))
    before=path.read_bytes();config=memory_configuration(root=root,mode="read_only")
    result=retrieve_experience("C15H10O4",["ZGC0119-204060","C15H10O4"],config,"S2")
    assert result["status"]=="matched" and result["hits"][0]["experience_kind"]=="historical_answer"
    assert result["hits"][0]["validation_status"]=="unverified_historical_claim"
    assert {c["tool"] for c in result["backend_calls"]}=={"semantic_search_memory","search_memory","read_memory"}
    assert result["backend_calls"][0]["status"]=="unavailable"
    assert path.read_bytes()==before and not (root/"_index").exists()
    assert memory_configuration(root=root,mode="read_only")==config


def test_shared_read_api_retains_root_boundary_and_requires_explicit_readonly(tmp_path):
    from macfin.tools.memory import read_memory,search_memory
    root,path=memory(tmp_path)
    assert json.loads(read_memory("EXPERIENCE",title=path.name,memory_root=str(root),read_only=True))["cards"]
    assert "Error" in read_memory("EXPERIENCE",title=path.name,memory_root=str(root))
    with pytest.raises(ValueError):search_memory("x",category="../",memory_root=str(root),read_only=True)
    result=json.loads(read_memory("EXPERIENCE",title="../../secret",memory_root=str(root),read_only=True))
    assert not result["cards"]


def test_experience_is_stage_evidence_not_fact_card_truth(tmp_path,monkeypatch):
    root,path=memory(tmp_path);monkeypatch.setenv("MACFIN_EMBED_MODEL",str(tmp_path/"missing"))
    before=path.read_bytes();remote=ModelTransport()
    run=service(tmp_path/"run",remote,memory_mode="read_only",memory_dir=root)
    run.run(spectrum(),run_id="with-experience")
    assert run.latest.policy.memory_read and not run.latest.policy.memory_write
    assert sum(r["tool"]=="retrieve_experience" for r in run.runner.records)==4
    retrieval=run.latest.formula_assessment.experience_retrieval
    assert retrieval.status=="matched" and retrieval.hits[0].sha256
    assert retrieval.evidence_refs[0] in {e.evidence_id for e in run.latest.evidence_registry}
    assert not any("historical" in e.description for e in run.latest.facts_result.fact_card.evidence)
    packet=json.loads(remote.calls[-1]["messages"][1]["content"])
    assert len(packet["experience_retrievals"])==4 and path.read_bytes()==before


def test_disabled_memory_performs_no_retrieval(tmp_path):
    remote=ModelTransport();run=service(tmp_path,remote,memory_mode="disabled")
    run.run(spectrum(),run_id="without-experience")
    assert not any(r["tool"]=="retrieve_experience" for r in run.runner.records)
    assert not run.latest.formula_assessment.experience_retrieval


def test_memory_change_rejects_resume_before_model_request(tmp_path,monkeypatch):
    root,path=memory(tmp_path);monkeypatch.setenv("MACFIN_EMBED_MODEL",str(tmp_path/"missing"))
    remote=ModelTransport();run=service(tmp_path/"run",remote,memory_mode="read_only",memory_dir=root)
    run.run(spectrum(),run_id="memory-snapshot",single_step=True)
    path.write_text(path.read_text(encoding="utf-8")+"\nChanged evidence",encoding="utf-8")
    resumed=service(tmp_path/"run",remote,memory_mode="read_only",memory_dir=root)
    with pytest.raises(ValueError,match="检查点"):resumed.resume(run_id="memory-snapshot")
    assert not remote.calls


def test_readonly_semantic_index_reuses_live_cards_without_rebuilding(tmp_path):
    import numpy as np
    root,path=memory(tmp_path);index=root/"_index";index.mkdir()
    (index/"chunks.json").write_text(json.dumps([dict(category="EXPERIENCE",title=path.name,content=path.read_text(encoding="utf-8"))]),encoding="utf-8")
    np.save(index/"vectors.npy",np.array([[1.,0.]]))
    store=_store();result=store.semantic_search(root,"query",4,lambda *a,**k:np.array([[1.,0.]]))
    assert result["status"]=="matched" and result["hits"][0]["score"]==1
    path.write_text("changed",encoding="utf-8")
    result=store.semantic_search(root,"query",4,lambda *a,**k:np.array([[1.,0.]]))
    assert result["status"]=="unavailable" and not result["hits"]
