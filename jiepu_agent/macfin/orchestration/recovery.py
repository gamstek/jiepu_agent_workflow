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
    from .family_review import load_reviews,review_hash
    root=Path(__file__).resolve().parents[2]
    paths=[*Path(__file__).parent.glob("*.py"),*root.glob("skills/*/rules/*.md")]
    from .legacy_prompts import LEGACY_FILES
    paths += [root/name for name in LEGACY_FILES]
    paths.append(root/"config/workflow_scoring.json")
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
                 stage_max_tokens=settings.stage_max_tokens)
    from .calculations import library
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
