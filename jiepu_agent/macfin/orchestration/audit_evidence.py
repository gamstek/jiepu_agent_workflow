"""Run-local, content-addressed inputs for the deterministic peak audit."""
from dataclasses import dataclass
from hashlib import sha256
import json
from types import MappingProxyType


AUDIT_TOOL = "peak_assignment_audit"
AUDIT_ROW_IDS = {
    "peaks": "peak_id",
    "fragments": "candidate_id",
    "paths": "path_id",
    "formula_losses": "candidate_id",
    "loss_observations": "observation_id",
}


def _digest(value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return sha256(canonical.encode("utf-8")).hexdigest()


def audit_arguments_digest(arguments, references, version):
    return _digest((AUDIT_TOOL, version, arguments, references))


class _FrozenDict(dict):
    """Read-only rows which the existing JSON writer can serialize directly."""

    def _reject_write(self, *args, **kwargs):
        raise TypeError("审计证据快照不能修改")

    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _reject_write

    def __deepcopy__(self, memo):
        return self


def _freeze(value):
    if isinstance(value, dict):
        return _FrozenDict((k, _freeze(v)) for k, v in value.items())
    if isinstance(value, (tuple, list)):
        return tuple(_freeze(v) for v in value)
    return value


def _plain(value):
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    return value


@dataclass(frozen=True, slots=True)
class _AuditRows:
    field: str
    digest: str
    rows: tuple
    by_id: MappingProxyType | None

    def __iter__(self):
        return iter(self.rows)


def audit_row_index(rows, id_field):
    if isinstance(rows, _AuditRows) and rows.by_id is not None and AUDIT_ROW_IDS[rows.field] == id_field:
        return rows.by_id
    return {row[id_field]: row for row in rows}


class AuditEvidenceStore:
    def __init__(self):
        self._sources = {}
        self._snapshots = {}
        self._recorded = set()

    def from_models(self, **columns):
        """Memoize by identity only for the workflow's frozen model tuples."""
        prepared = {}
        for field, models in columns.items():
            prior = self._sources.get(field)
            if prior is not None and prior[0] is models:
                prepared[field] = prior[1]
                continue
            snapshot = self._intern(field, [row.model_dump(mode="json") for row in models])
            if isinstance(models, tuple):
                self._sources[field] = (models, snapshot)
            prepared[field] = snapshot
        return prepared

    def _intern(self, field, rows, expected=None):
        digest = _digest((field, rows))
        if expected is not None and digest != expected:
            raise ValueError(f"审计证据快照哈希不一致：{field}")
        if digest not in self._snapshots:
            frozen = _freeze(rows)
            id_field = AUDIT_ROW_IDS[field]
            try:
                index = MappingProxyType({row[id_field]: row for row in frozen})
            except (KeyError, TypeError):
                # The original tool rejects malformed inputs and records its error.
                index = None
            self._snapshots[digest] = _AuditRows(field, digest, frozen, index)
        return self._snapshots[digest]

    def split(self, arguments):
        snapshots = {}
        for field in AUDIT_ROW_IDS:
            if field in arguments:
                rows = arguments[field]
                if isinstance(rows, _AuditRows) and self._snapshots.get(rows.digest) is rows and rows.field == field:
                    snapshots[field] = rows
                else:
                    snapshots[field] = self._intern(field, list(rows))
        return {field: rows for field, rows in arguments.items() if field not in snapshots}, snapshots

    def record_fields(self, snapshots, arguments_digest):
        metadata = dict(argument_snapshot_refs={field: snapshot.digest for field, snapshot in snapshots.items()},
                        arguments_sha256=arguments_digest)
        definitions = {field: snapshot.rows for field, snapshot in snapshots.items()
                       if snapshot.digest not in self._recorded}
        if definitions:
            metadata["argument_snapshots"] = definitions
        return metadata

    def mark_recorded(self, snapshots):
        self._recorded.update(snapshot.digest for snapshot in snapshots.values())

    def load_record(self, record):
        """Read flat or compact history and verify every definition and call binding."""
        arguments = record.get("arguments")
        if not isinstance(arguments, dict):
            raise ValueError("审计记录缺少工具参数")
        if "argument_snapshot_refs" not in record:
            if "argument_snapshots" in record or "arguments_sha256" in record:
                raise ValueError("审计记录缺少证据快照引用")
            return self.split(arguments)
        references = record["argument_snapshot_refs"]
        definitions = record.get("argument_snapshots", {})
        version = record.get("version")
        if (not isinstance(references, dict) or not isinstance(definitions, dict) or not isinstance(version, str)
                or references.keys() != AUDIT_ROW_IDS.keys() or not definitions.keys() <= references.keys()
                or not all(isinstance(digest, str) for digest in references.values())
                or arguments.keys() & references.keys()
                or record.get("arguments_sha256") != audit_arguments_digest(arguments, references, version)):
            raise ValueError("审计记录的参数或证据快照引用不一致")
        snapshots = {}
        for field, digest in references.items():
            if field in definitions:
                snapshots[field] = self._intern(field, definitions[field], expected=digest)
            else:
                snapshot = self._snapshots.get(digest)
                if digest not in self._recorded or snapshot is None or snapshot.field != field:
                    raise ValueError(f"审计记录缺少证据快照：{field}")
                snapshots[field] = snapshot
        self.mark_recorded(snapshots)
        return arguments, snapshots


def materialize_tool_arguments(records, call_id):
    """Recover a call's independent, JSON-compatible arguments from tool_calls.json."""
    store = AuditEvidenceStore()
    for record in records:
        if record["tool"] == AUDIT_TOOL:
            arguments, snapshots = store.load_record(record)
            if record["call_id"] == call_id:
                return _plain({**arguments, **{field: snapshot.rows for field, snapshot in snapshots.items()}})
        elif record["call_id"] == call_id:
            return _plain(record["arguments"])
    raise KeyError(call_id)
