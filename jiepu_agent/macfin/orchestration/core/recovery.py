"""Run-local durable checkpoints, compatibility manifests and process leases."""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

ENGINE_VERSION="langgraph-workflow-0.38"


def fingerprint(settings,tool_version,*,family_reviews=None,execution_scope=None):
    from ..spectrum.family_review import load_reviews,review_hash
    root=Path(__file__).resolve().parents[3]
    orch_root=Path(__file__).resolve().parents[1]
    paths=[*(p for p in orch_root.rglob("*.py") if "__pycache__" not in p.parts),*root.glob("skills/*/rules/*.md")]
    from ..llm.legacy_prompts import LEGACY_FILES
    paths += [root/name for name in LEGACY_FILES]
    paths.append(root/"config/workflow_scoring.json")
    kg_rule_execution = settings.s3_context_mode == "evidence_first" and getattr(settings, "s3_kg_rule_execution", False)
    digest=hashlib.sha256()
    for path in sorted(paths):
        digest.update(str(path.relative_to(root)).encode());digest.update(path.read_bytes())
    packages={}
    for name in ("langgraph","langgraph-checkpoint","langgraph-checkpoint-sqlite","pydantic","rdkit"):
        try:packages[name]=version(name)
        except PackageNotFoundError:packages[name]="unavailable"
    # Keys can be rotated. Endpoint/model/output parameters cannot silently change
    # the meaning of a resumed analysis. No key is included in the manifest.
    profile=dict(base_url=settings.base_url.rstrip("/"),model=settings.model,timeout=settings.timeout,max_tokens=settings.max_tokens,
                  stage_max_tokens=settings.stage_max_tokens, s3_context_mode=settings.s3_context_mode,
                  s3_max_input_tokens=settings.s3_max_input_tokens, s3_total_input_tokens=settings.s3_total_input_tokens,
                  s3_context_window=settings.s3_context_window, s4_table=getattr(settings, "s4_table", False),
                  delivery_table=getattr(settings, "delivery_table", False))
    if settings.s3_context_mode == "evidence_first":
        profile["s4_program_composition"] = getattr(settings, "s4_program_composition", True)
    if settings.s3_tokenizer_file:
        profile["s3_tokenizer_sha256"] = hashlib.sha256(Path(settings.s3_tokenizer_file).read_bytes()).hexdigest()
    if settings.reasoning_effort:
        profile["reasoning_effort"] = settings.reasoning_effort
    if settings.s3_context_mode == "evidence_first":
        profile["s3_decision_projection"] = getattr(settings, "s3_decision_projection", True)
        profile["s3_evidence_factoring"] = getattr(settings, "s3_evidence_factoring", True)
        profile["s3_compact_response"] = getattr(settings, "s3_compact_response", False)
        profile["s3_candidate_matrix"] = getattr(settings, "s3_candidate_matrix", True)
        if profile["s3_candidate_matrix"]:
            profile["s3_relative_channels"] = getattr(settings, "s3_relative_channels", True)
        profile["s3_assignment_refs"] = getattr(settings, "s3_assignment_refs", False)
        profile.update({name: getattr(settings, name, False) for name in (
            "s3_cache_layout", "s3_kg_split", "s3_targeted_retry", "s3_review_pool")})
    if kg_rule_execution:
        from ..kg.scaffold_kg_store import SCAFFOLD_KG_PATH

        profile["s3_kg_rule_execution"] = True
        profile["s3_kg_reference_tokens"] = getattr(settings, "s3_kg_reference_tokens", 0)
        profile["s3_kg_database_sha256"] = hashlib.sha256(SCAFFOLD_KG_PATH.read_bytes()).hexdigest()
    from ..spectrum.calculations import library
    digest.update(json.dumps(library.library_sources(),sort_keys=True,ensure_ascii=False).encode())
    digest.update(json.dumps(dict(profile=profile,packages=packages,tool_version=tool_version,
        execution_scope=execution_scope,
        family_review_hash=review_hash(family_reviews if family_reviews is not None else load_reviews())),sort_keys=True).encode())
    return digest.hexdigest(),packages


@contextmanager
def checkpoint_saver(directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    connection=sqlite3.connect(str(directory/"checkpoints.sqlite"),check_same_thread=False)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        yield SqliteSaver(connection,serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
    finally:
        connection.close()


@contextmanager
def run_lease(directory):
    """One active writer per run, across threads and processes; released on crash."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    with (directory/".workflow.lock").open("a+b") as handle:
        if os.name=="nt":
            import msvcrt
            if handle.seek(0,2)==0:handle.write(b"0");handle.flush()
            handle.seek(0)
            try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as exc:raise RuntimeError("该运行已有执行进程，不能同时单步或恢复") from exc
            try:yield
            finally:handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as exc:raise RuntimeError("该运行已有执行进程，不能同时单步或恢复") from exc
            try:yield
            finally:fcntl.flock(handle,fcntl.LOCK_UN)


def read_json(path,default=None):
    path=Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default
