"""Run-local append logs. All reads that repair a torn tail require the run lease."""
from copy import deepcopy
import json
import os

from .recovery import read_json


class AuditError(RuntimeError):
    """An audit failure must stop execution before another request or checkpoint."""


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _append(path, entry):
    line = (compact_json(entry) + "\n").encode("utf-8")
    with path.open("ab") as stream:
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())


def _read_entries(path, run_id):
    if not path.is_file():
        raise AuditError(f"缺少 {path.name}，无法安全恢复本次运行")
    with path.open("r+b") as stream:
        while True:
            start = stream.tell()
            line = stream.readline()
            if not line:
                break
            try:
                entry = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                if line.endswith(b"\n"):
                    raise AuditError(f"{path.name} 损坏，字节位置 {start}") from exc
                # A process can die halfway through the last UTF-8 line.
                stream.truncate(start)
                break
            if not isinstance(entry, dict) or entry.get("run_id") != run_id:
                raise AuditError(f"{path.name} 与当前运行不匹配")
            if not line.endswith(b"\n"):
                # A complete response without its newline is still reusable.
                stream.write(b"\n")
            yield entry


class CallJournal:
    """One index per call, including failures. Later events replace changed fields."""

    def __init__(self, directory, kind, run_id):
        self.kind = kind
        self.run_id = run_id
        self.path = directory / f"{kind}_events.jsonl"
        self.snapshot = directory / f"{kind}_calls.json"
        self.previous = []
        self.dirty = True
        self.sequence = 0

    def restore(self):
        for entry in _read_entries(self.path, self.run_id):
            index = entry.get("index")
            changes = entry.get("set")
            removed = entry.get("remove", [])
            if (entry.get("seq") != self.sequence + 1 or type(index) is not int
                    or not 0 <= index <= len(self.previous) or not isinstance(changes, dict)
                    or not isinstance(removed, list) or not all(isinstance(k, str) for k in removed)):
                raise AuditError(f"{self.path.name} 调用事件无效，序号 {self.sequence + 1}")
            if index == len(self.previous):
                self.previous.append({})
            row = self.previous[index]
            if not set(removed) <= row.keys() or len(set(removed)) != len(removed):
                raise AuditError(f"{self.path.name} 移除字段无效，序号 {self.sequence + 1}")
            for key in removed:
                del row[key]
            row.update(changes)
            self.sequence += 1
        saved = read_json(self.snapshot)
        # Never downgrade a response already present in a published snapshot.
        if saved is not None:
            identity = "request_key" if self.kind == "model" else "call_id"
            if not isinstance(saved, list) or len(saved) > len(self.previous):
                raise AuditError(f"{self.path.name} 与调用快照不一致，停止恢复")
            for old, new in zip(saved, self.previous):
                if (not isinstance(old, dict) or old.get(identity) != new.get(identity)
                        or ("response" in old and old["response"] != new.get("response"))):
                    raise AuditError(f"{self.path.name} 与调用快照不一致，停止恢复")
        self.dirty = saved != self.previous
        return deepcopy(self.previous)

    def record(self, records, *, snapshot=False):
        if len(records) < len(self.previous):
            raise AuditError("运行中的调用记录不可删除")
        # New tool invocations only append. Replays and snapshot boundaries also
        # check earlier rows. A model follow-up can edit a prior response's audit.
        start = len(self.previous) if (self.kind == "tool" and not snapshot
                                       and len(records) > len(self.previous)) else 0
        for index in range(start, len(records)):
            row = records[index]
            new = index == len(self.previous)
            old = {} if new else self.previous[index]
            if not new and old == row:
                continue
            changed = {k: v for k, v in row.items() if k not in old or old[k] != v}
            entry = dict(run_id=self.run_id, seq=self.sequence + 1, index=index, set=changed)
            removed = old.keys() - row.keys()
            if removed:
                entry["remove"] = sorted(removed)
            _append(self.path, entry)
            if new:
                self.previous.append(old)
            for key in removed:
                del old[key]
            old.update(deepcopy(changed))
            self.sequence += 1
            self.dirty = True


class RunAudit:
    format = "jsonl-v1"

    def __init__(self, directory, run_id):
        self.run_id = run_id
        self.events = directory / "events.jsonl"
        self.calls = {kind: CallJournal(directory, kind, run_id) for kind in ("tool", "model")}
        self.failed = False

    def create(self):
        paths = [self.events, *(log.path for log in self.calls.values())]
        if any(path.exists() for path in paths):
            raise ValueError("输出目录已有运行事件，请使用新的输出目录")
        for path in paths:
            path.touch(exist_ok=False)

    def restore(self, runner, client):
        # Workflow events are diagnostic. LangGraph alone decides which node runs.
        for _ in _read_entries(self.events, self.run_id):
            pass
        runner.restore(self.calls["tool"].restore())
        client.restore(self.calls["model"].restore())

    def event(self, event):
        _append(self.events, dict(run_id=self.run_id, **event.model_dump(mode="json")))

    def record(self, kind, records, *, snapshot=False):
        try:
            self.calls[kind].record(records, snapshot=snapshot)
        except Exception as exc:
            # Do not append over a partial write from a failed persistence callback.
            self.failed = True
            raise AuditError(f"{kind} 调用记录写入失败，已停止执行") from exc
