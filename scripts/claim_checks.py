"""Optional observation checks and read-only reconciliation of labelled tables."""
import json
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import re
# v5 claims use one stable binding key across JSON, tables, prose and figures.
# Keep this helper module dependency-free so an analysis script can copy the
# small primitives into a clean output directory when required.
CLAIM_KEY_FIELDS = ("endpoint", "group", "metric", "direction", "unit", "n")


def claim_key(claim):
    """Return the order-independent binding key for one claim record."""
    if not isinstance(claim, dict):
        raise TypeError("claim must be a mapping")
    missing = [field for field in CLAIM_KEY_FIELDS if field not in claim]
    if missing:
        raise ValueError("claim missing " + ", ".join(missing))
    return tuple(claim[field] for field in CLAIM_KEY_FIELDS)


def _label_token(value):
    return re.sub(r"[^0-9a-z]+", "", str(value).casefold())


def _valid_number(value):
    return (type(value) in (int, float) and not isinstance(value, bool) and
            (type(value) is int or math.isfinite(value)))


def validate_claims(claims, *, require_endpoint=True):
    """Validate claim records and return errors without mutating the input."""
    if isinstance(claims, dict) or isinstance(claims, (str, bytes)):
        return {"ok": False, "errors": ["claims must be a sequence"], "warnings": []}
    try:
        rows = list(claims)
    except TypeError:
        return {"ok": False, "errors": ["claims must be a sequence"], "warnings": []}
    errors, warnings, keys, normalised = [], [], [], []
    endpoint_present = []
    for index, claim in enumerate(rows):
        if not isinstance(claim, dict):
            errors.append(f"claim[{index}] must be an object")
            continue
        missing = [field for field in CLAIM_KEY_FIELDS if field not in claim]
        if missing:
            errors.append(f"claim[{index}] missing {', '.join(missing)}")
            endpoint_present.append("endpoint" in claim and bool(str(claim.get("endpoint")).strip()))
            continue
        endpoint_present.append(claim.get("endpoint") is not None and
                               bool(str(claim.get("endpoint")).strip()))
        if not isinstance(claim.get("endpoint"), str) or not str(claim.get("endpoint")).strip():
            errors.append(f"claim[{index}] endpoint is empty")
        if not isinstance(claim.get("group"), str) or not str(claim.get("group", "")).strip():
            errors.append(f"claim[{index}] group is empty")
        if not isinstance(claim.get("metric"), str) or not str(claim.get("metric", "")).strip():
            errors.append(f"claim[{index}] metric is empty")
        if not isinstance(claim.get("direction"), str) or not str(claim.get("direction", "")).strip():
            errors.append(f"claim[{index}] direction is empty")
        if not isinstance(claim.get("unit"), str) or not str(claim.get("unit", "")).strip():
            errors.append(f"claim[{index}] unit is empty")
        n = claim.get("n")
        if not _valid_number(n) or int(n) != n or n < 0:
            errors.append(f"claim[{index}] n must be a non-negative integer")
        if "value" in claim and not _valid_number(claim["value"]):
            errors.append(f"claim[{index}] value must be finite")
        try:
            key = claim_key(claim)
            hash(key)
            keys.append(key)
            normalised.append(dict(claim))
        except ValueError:
            continue
        except TypeError:
            errors.append(f"claim[{index}] composite key values must be hashable")
            continue
    if require_endpoint and endpoint_present and not all(endpoint_present):
        errors.append("some claims are missing endpoint")
    if endpoint_present and any(endpoint_present) and not all(endpoint_present):
        errors.append("partial endpoint column is unsafe for report binding")
    counts = Counter(keys)
    for key, count in counts.items():
        if count > 1:
            errors.append("duplicate composite key " + repr(key))
    by_base = {}
    for row in normalised:
        base = tuple(row.get(field) for field in ("endpoint", "group", "metric"))
        by_base.setdefault(base, []).append(row)
    for base, group in by_base.items():
        for field in ("direction", "unit", "n"):
            values = {row.get(field) for row in group}
            if len(values) > 1:
                errors.append(f"conflicting {field} for {base!r}")
    buckets = {}
    for row in normalised:
        key = (row.get("endpoint"), _label_token(row.get("group")))
        buckets.setdefault(key, set()).add(row.get("group"))
    for key, values in buckets.items():
        if len(values) > 1:
            warnings.append(f"group label collision for {key[0]!r}: use disambiguate_group_labels")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "keys": keys, "claims": normalised}


def disambiguate_group_labels(claims):
    """Add presentation-only labels for endpoint-local normalized collisions."""
    rows = [dict(row) for row in claims]
    buckets = {}
    for row in rows:
        endpoint = row.get("endpoint", "")
        group = row.get("group", "")
        buckets.setdefault((endpoint, _label_token(group)), set()).add(str(group))
    for key, values in buckets.items():
        if len(values) < 2:
            continue
        members = sorted(values)
        suffix = {member: index + 1 for index, member in enumerate(members)}
        for row in rows:
            if (row.get("endpoint", ""), _label_token(row.get("group", ""))) == key:
                group = str(row.get("group", ""))
                row["group_label"] = f"{group} ({suffix[group]})"
    return rows


def format_claim_value(value, *, decimals=2):
    """Format a value while keeping tiny non-zero estimates visibly non-zero."""
    if not _valid_number(value):
        raise ValueError("claim value must be finite")
    if type(decimals) is not int or decimals < 0 or decimals > 15:
        raise ValueError("decimals must be an integer from 0 to 15")
    number = Decimal(str(value))
    if number == 0:
        return "0"
    quantum = Decimal(1).scaleb(-decimals)
    rounded = number.quantize(quantum, rounding=ROUND_HALF_UP)
    if rounded == 0:
        return f"{float(number):.{max(1, decimals)}e}"
    text = format(rounded, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def claims_to_graph_data(claims, *, decimals=None):
    """Create figure rows from claims without recomputing or reordering them."""
    rows = disambiguate_group_labels(claims)
    result = []
    for row in rows:
        item = dict(row)
        item["label"] = item.get("group_label", item.get("group", ""))
        if decimals is not None and "value" in item:
            item["display_value"] = format_claim_value(item["value"], decimals=decimals)
        result.append(item)
    return result


def check_membership(eligible, used, *, label="analysis"):
    """Compare two iterables at the same grain, including repeated/composite keys."""
    def key(x):
        if isinstance(x, (tuple, list)) and x:
            return tuple(map(key, x))
        if isinstance(x, str) and x.strip():
            return x
        if type(x) is int or (type(x) is float and math.isfinite(x)):
            return x
        raise ValueError(f"stage 3 {label}: need nonempty, finite observation keys")

    if any(isinstance(x, (str, bytes)) for x in (eligible, used)):
        raise ValueError("pass a sequence of IDs, not one string")
    expected, actual = (Counter(map(key, rows)) for rows in (eligible, used))
    if expected != actual:
        missing, extra = expected - actual, actual - expected
        raise ValueError(f"stage 3 {label}: missing {missing.total()} {list(missing)[:3]}, "
                         f"extra {extra.total()} {list(extra)[:3]}. Check filters and join keys.")
    return {"n": actual.total(), "distinct": len(actual)}


ALIASES = {"mean":"mean", "均值":"mean", "平均值":"mean", "value":"value", "数值":"value",
           "n":"n", "样本量":"n", "p":"p", "p_value":"p", "p_adj":"p_adj",
           "unit":"unit", "单位":"unit", "endpoint":"endpoint", "指标":"endpoint",
           "group":"group", "组别":"group", "组":"group", "分组":"group", "median":"median",
           "中位数":"median", "sample sd":"sd", "样本标准差":"sd"}


def _tables(text):
    """Conservative Markdown subset. Guessing units or table identity can invent failures."""
    def split(line):
        return [cell.strip().strip("*").strip() for cell in line.strip().strip("|").split("|")]
    lines = text.splitlines()
    for i, sep in enumerate(lines[1:], 1):
        if "|" not in sep or not all(re.fullmatch(r":?-+:?", s) for s in split(sep)):
            continue
        fields, units = [], {}
        header = split(lines[i-1])
        if len(header) != len(split(sep)):
            continue
        for j, cell in enumerate(header):
            name, unit = re.fullmatch(r"(.*?)(?:\s*[(（]([^()（）]*)[)）])?", cell).groups()
            field = ALIASES.get(name.strip().lower(), f"_{j}")
            fields.append(field)
            if unit:
                units[field] = unit.strip()
        if "group" not in fields and fields[0].startswith("_"):
            fields[0] = "label"
        if not ({"group","label"} & set(fields) and {"mean","value","median","p","p_adj"} & set(fields)):
            continue
        rows = []
        for line in lines[i+1:]:
            if "|" not in line or re.fullmatch(r"[\s|:-]+", line):
                break
            cells = split(line)
            if len(cells) != len(fields):
                break
            rows.append(dict(zip(fields, cells)))
        if rows:
            yield rows, units, len(fields) == len(set(fields))


def _match(text, expected, field, unit, display):
    """Return True, False, or None for uncertain semantic mappings."""
    if type(expected) not in (int, float) or (type(expected) is float and not math.isfinite(expected)):
        return None
    text = text.replace("−", "-").strip()
    prob = field in {"p", "p_adj"}
    goal = Decimal(str(expected))
    if field not in {"n","p","p_adj"}:
        if text.endswith("%"):
            if display and display != "%":
                return None
            display, text = "%", text[:-1].strip()
        if display == "%" and unit == "fraction":
            goal *= 100
        elif display and unit and display != unit:
            return None
        elif display == "%" and not unit:
            return None
    op = text[0] if text and text[0] in "<>" else ""
    if op and not prob:
        return None
    raw = text[1:].strip() if op else text
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", raw):
        return None
    try:
        shown = Decimal(raw)
        if op:
            return goal < shown if op == "<" else goal > shown
        if field == "n" or (prob and shown == 0):
            return goal == shown
        exponent = shown.as_tuple().exponent
        if not -320 <= exponent <= 308:
            return None
        return abs(goal - shown) <= Decimal("0.5").scaleb(exponent)
    except InvalidOperation:
        return None


def check_report(text, result):
    """Return contradictions and review notes. Restrict hard failures to complete keys."""
    raw = result.get("groups") or result.get("group_stats")
    if isinstance(raw, dict):
        if any(str(v.get("group", k)) != str(k) for k, v in raw.items() if isinstance(v, dict)):
            return [], ["verify conflicting group keys in results"]
        records = [dict(v, group=k) for k, v in raw.items() if isinstance(v, dict)]
    elif isinstance(raw, list):
        records = [v for v in raw if isinstance(v, dict) and "group" in v]
    else:
        return [], []
    if not records:
        return [], []
    tables = list(_tables(text))
    if not tables:
        return [], []
    review = ["verify table identity, group/endpoint labels and units manually"]
    if len(tables) != 1:
        return [], review
    rows, units, unique = tables[0]
    def identity(row):
        key = str(row.get("group", row.get("label", "")))
        return str(row["endpoint"]) + "/" + key if "endpoint" in row else key
    lookup = {identity(v): v for v in records}
    if not unique or len(lookup) != len(records) or len(records) != len(raw):
        return [], review
    keys = []
    for row in rows:
        label = identity(row)
        keys.append(label if label in lookup else label.partition(" (")[0])
    if Counter(keys) != Counter(lookup.keys()):
        return [], review
    errors, notes, uncertain = [], [], False
    for row, name in zip(rows, keys):
        ref = lookup[name]
        for field in ("n", "mean", "sd", "median", "value", "p", "p_adj"):
            source = "p_value" if field == "p" and field not in ref else field
            if field not in row or source not in ref:
                continue
            unit = ref.get("unit") or result.get("value_unit") or result.get("unit")
            display = row.get("unit") or units.get(field)
            if field in units and display != units[field]:
                uncertain = True
                continue
            ok = _match(row[field], ref[source], field, unit, display)
            if ok is None:
                uncertain = True
                if display == "%" or row[field].endswith("%"):
                    # Even if units are unspecified, a mix-up may fit neither scale.
                    if all(_match(row[field], ref[source], field, u, display) is False
                           for u in ("fraction", "%")):
                        notes.append(f"verify stage 5 {name} {field}: check percentage scale or group")
            elif not ok:
                message = f"stage 5 {name} {field}: report {row[field]!r}, result {ref[source]!r}"
                if "label" in row or name != identity(row):
                    notes.append("verify " + message)
                else:
                    errors.append(message)
    return errors, notes + (review if uncertain else [])


_READBACK_KEY_FIELDS = CLAIM_KEY_FIELDS
_READBACK_VALUE_FIELDS = ("value", "estimate", "mean", "median", "statistic", "p_value")
def _readback_records(result):
    raw = result.get("claims", result.get("groups", result.get("group_stats"))) if isinstance(result, dict) else None
    if isinstance(raw, list):
        return [dict(row) for row in raw if isinstance(row, dict)]
    if isinstance(raw, dict):
        if any(field in raw for field in _READBACK_KEY_FIELDS):
            return [dict(raw)]
        return [dict(value, group=key) for key, value in raw.items() if isinstance(value, dict)]
    return []
def _readback_key(row):
    return tuple(row.get(field, "") for field in _READBACK_KEY_FIELDS)
def _readback_value(row):
    return next((row[field] for field in _READBACK_VALUE_FIELDS if field in row), None)
def _readback_json(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return repr(value)
def _readback_path(value, path):
    for part in str(path).split("."):
        try:
            value = value[int(part)] if isinstance(value, list) else value[part]
        except (KeyError, IndexError, TypeError, ValueError):
            return False, None
    return True, value
def _readback_contains(text, token):
    token = str(token)
    if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", token):
        return re.search(r"(?<![\d.])" + re.escape(token) + r"(?![\d.])", str(text)) is not None
    return token in str(text)
def check_changed_input_readback(before_result, after_result, *, before_report="", after_report="",
                                 before_graph=None, after_graph=None, expected_changed=None,
                                 stale_tokens=None):
    """Validate changed-input propagation without running or mutating an analysis."""
    if not isinstance(before_result, dict) or not isinstance(after_result, dict):
        return {"ok": False, "errors": ["before_result and after_result must be objects"],
                "warnings": [], "changed": [], "checked": []}
    errors, warnings, changed, checked = [], [], [], []
    before_rows = {_readback_key(row): row for row in _readback_records(before_result)}
    after_rows = {_readback_key(row): row for row in _readback_records(after_result)}
    requested = list(expected_changed or [])
    if not requested:
        requested = [key for key in before_rows if key in after_rows]
    for item in requested:
        path, key = (item, None) if isinstance(item, str) else (None, item)
        if isinstance(item, dict):
            path, key = item.get("path"), item.get("key")
            if key is None and all(field in item for field in _READBACK_KEY_FIELDS):
                key = tuple(item[field] for field in _READBACK_KEY_FIELDS)
        if path:
            ok_a, old = _readback_path(before_result, path)
            ok_b, new = _readback_path(after_result, path)
            checked.append(path)
        else:
            try:
                key = tuple(key)
            except TypeError:
                errors.append(f"invalid expected_changed item: {item!r}"); continue
            old_row, new_row = before_rows.get(key), after_rows.get(key)
            ok_a, ok_b = old_row is not None, new_row is not None
            old, new = _readback_value(old_row), _readback_value(new_row)
            checked.append(key)
        if not ok_a or not ok_b:
            errors.append(f"changed claim path or key missing: {item!r}"); continue
        if old == new:
            errors.append(f"expected changed claim {item!r}, but value stayed {old!r}"); continue
        changed.append({"path": path, "key": key, "before": old, "after": new})
    if changed and before_report and after_report and before_report == after_report:
        errors.append("report did not change after changed-input rerun")
    if changed and before_graph is not None and after_graph is not None and _readback_json(before_graph) == _readback_json(after_graph):
        errors.append("graph source did not change after changed-input rerun")
    surface = "\n".join(_readback_json(x) if not isinstance(x, str) else x
                         for x in (after_result, after_report, after_graph) if x is not None)
    for token in stale_tokens or ():
        if _readback_contains(surface, token):
            errors.append(f"stale token remains after changed-input rerun: {token}")
    if not changed:
        errors.append("no claim changed after changed-input rerun")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "changed": changed, "checked": checked}
