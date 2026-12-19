"""Append-only stage history, recovery checks and a small JSON contract validator."""
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from data_probe import sha256_file


def replay(records):
    """Recompute valid stages, invalidating all dependents on reexecution."""
    live, pending = {}, set()
    for row in records:
        if not isinstance(row, dict) or type(row.get("stage")) is not int or row["stage"] not in range(1, 6):
            raise ValueError("invalid stage record")
        stage = row["stage"]
        if row.get("status") not in ("completed", "degraded", "rolled_back"):
            raise ValueError(f"stage {stage}: unknown or unfinished status, verify before reuse")
        rollback = row.get("status") == "rolled_back"
        target = row.get("rollback_to") if rollback else stage
        if type(target) is not int or not 1 <= target <= stage:
            raise ValueError("invalid rollback target")
        for key in list(live):
            if key >= target:
                pending.add(key)
                del live[key]
        if rollback:
            pending.update((target, stage))
        else:
            if pending and min(pending) < stage:
                raise ValueError(f"resume stage {min(pending)} before {stage}")
            pending.discard(stage)
            live[stage] = row
    return live, sorted(pending)


def problems(live, work):
    for stage, row in live.items():
        if row.get("missing_artifacts"):
            yield f"stage {stage}: missing {row['missing_artifacts']}"
        artifacts = row.get("artifacts") or []
        if not isinstance(artifacts, list):
            raise ValueError(f"stage {stage}: artifacts must be a list")
        for a in artifacts:
            if isinstance(a, dict) and a.get("exists") is False:
                yield f"stage {stage}: missing {a.get('path', 'file')}"
            elif isinstance(a, dict) and a.get("sha256"):
                raw = a.get("resolved_path") or a.get("path")
                if not isinstance(raw, str) or not raw:
                    raise ValueError(f"stage {stage}: invalid artifact path")
                p = Path(raw)
                if not p.is_absolute():
                    p = Path(work) / p
                if not p.is_file() or sha256_file(p) != a["sha256"]:
                    yield f"stage {stage}: changed or missing {p}; rerun stage {stage}"


def checkpoint(work, stage, name, *, status="completed", artifacts=(), n_in=None,
               n_out=None, rollback_to=None, note=""):
    """Relative artifacts resolve against work. Pass absolute paths for outputs."""
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    path = work / "checkpoints.json"
    ledger = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {"schema_version": "1.1", "records": []}
    if not isinstance(ledger, dict) or not isinstance(ledger.get("records"), list):
        raise ValueError("invalid ledger; preserve it and recover from a verified copy")
    if status not in {"completed", "degraded", "rolled_back"}:
        raise ValueError("invalid stage status")
    if status == "rolled_back":
        rollback_to = max(1, stage-1) if rollback_to is None else rollback_to
    elif rollback_to is not None:
        raise ValueError("rollback_to requires rolled_back status")
    for count in (n_in, n_out):
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("invalid count")
    entries, missing = [], []
    for raw in ([artifacts] if isinstance(artifacts, (str, Path)) else artifacts):
        p = (work / raw).resolve()
        ok = p.is_file() and p.stat().st_size > 0
        if not ok:
            missing.append(str(raw))
        entries.append(dict(path=str(raw), resolved_path=str(p), exists=ok,
                            size_bytes=p.stat().st_size if ok else 0, sha256=sha256_file(p) if ok else ""))
    if missing and status == "completed":
        raise ValueError(f"missing or empty files: {missing}")
    rows = ledger["records"]
    now = datetime.now(timezone.utc).isoformat()
    record = dict(seq=len(rows)+1, timestamp=now, stage=stage, name=name, status=status,
                  n_in=n_in, n_out=n_out, delta_n=n_out-n_in if None not in (n_in,n_out) else None,
                  artifacts=entries, missing_artifacts=missing, rollback_to=rollback_to, note=note)
    if status == "rolled_back":
        record["diagnosis"] = note or f"rerun from stage {rollback_to}"
    rows.append(record)
    live, pending = replay(rows)
    if status == "completed":
        issue = next(problems(live,work), None)
        if issue:
            raise ValueError(issue)
    ledger.update(updated_at=now, latest_stage=stage, pending_stages=pending,
                  active_rollback_to=pending[0] if pending else None)
    with NamedTemporaryFile("w", encoding="utf-8", dir=work, delete=False) as tmp:
        json.dump(ledger,tmp,ensure_ascii=False,indent=2)
    Path(tmp.name).replace(path)
    return dict(ok=True, ledger_path=str(path), total_records=len(rows), record=record,
                resume_stage=ledger["active_rollback_to"])


def validate(value, schema, path="$", root=None, depth=0):
    """Check common local JSON Schema constraints without external dependencies."""
    if not isinstance(schema, dict) or depth > 32:
        return
    if root is None:
        root = schema
    ref = schema.get("$ref")
    if isinstance(ref,str) and ref.startswith("#/"):
        part = root
        for k in ref[2:].split("/"):
            part = part.get(k) if isinstance(part,dict) else None
        yield from validate(value, part, path, root, depth+1)
    for sub in schema.get("allOf") or []:
        yield from validate(value, sub, path, root, depth+1)
    kinds = schema.get("type")
    types = {"object":dict, "array":list, "string":str, "number":(int,float),
             "integer":int, "boolean":bool, "null":type(None)}
    def matches(k):
        return k not in types or (isinstance(value,types[k]) and
            not (k in ("number","integer") and isinstance(value,bool)))
    if kinds and not any(matches(k) for k in (kinds if isinstance(kinds,list) else [kinds])):
        yield f"{path}: expected {kinds}"
        return
    if "enum" in schema and value not in schema["enum"]:
        yield f"{path}: outside enum"
    if isinstance(value,float) and not math.isfinite(value):
        yield f"{path}: nonfinite"
    if isinstance(value,dict):
        for k in schema.get("required") or []:
            if k not in value:
                yield f"{path}.{k}: missing"
        props = schema.get("properties") or {}
        for k,v in value.items():
            if k not in props and schema.get("additionalProperties") is False:
                yield f"{path}.{k}: extra key"
            yield from validate(v,props.get(k),f"{path}.{k}",root,depth+1)
    elif isinstance(value,list) and "items" in schema:
        for i,v in enumerate(value):
            yield from validate(v,schema["items"],f"{path}[{i}]",root,depth+1)
