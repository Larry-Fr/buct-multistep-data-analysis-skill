"""Portable, standard-library analysis and handoff. Run as a script to verify a delivery."""
import csv
import json
import math
import platform
import sys
from collections import defaultdict
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import east_asian_width

from stage_ledger import checkpoint, sha256_file
from stat_methods import describe_series, _kw_stat

EVIDENCE = "run_evidence.json"
HELPERS = ("study.py", "stage_ledger.py", "stat_methods.py")


def install(folder):
    """Copy only runtime modules. Check every name before touching any file."""
    folder = Path(folder).resolve()
    files = {folder/n: Path(__file__).with_name(n).read_bytes() for n in HELPERS}
    for p, data in files.items():
        if p.is_symlink() or (p.exists() and (not p.is_file() or p.read_bytes() != data)):
            raise ValueError(f"Keep existing {p}. Choose a separate output directory.")
    folder.mkdir(parents=True, exist_ok=True)
    for p, data in files.items():
        if not p.exists():
            with p.open("xb") as f:
                f.write(data)
    return list(HELPERS)


def _json(path, obj):
    text = json.dumps(obj, allow_nan=False, ensure_ascii=False, indent=2)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        f.write(text + "\n")
    Path(f.name).replace(path)


def _sources(folder):
    return sorted(p for p in folder.rglob("*") if p.is_file())


def _input(out):
    sibling = out.parent/"input"
    return sibling if sibling.is_dir() else Path("/input")


def _inside(folder, name):
    path = (folder/name).resolve()
    if not path.is_relative_to(folder) or path == folder:
        raise ValueError(f"Expected a file inside {folder}: {name}")
    return path


def _measured(rows, by, value, key):
    values, seen, labels = defaultdict(list), set(), {}
    for i, row in enumerate(rows, 1):
        label, v = row[by], row[value]
        if label is None or not str(label).strip() or isinstance(v, bool) or v is None:
            raise ValueError(f"Row {i}: missing group or invalid measurement")
        name = str(label)
        if labels.setdefault(name, label) != label:
            raise ValueError(f"Ambiguous group label {name}")
        if key is not None:
            rid = row[key]
            if rid is None or not str(rid).strip() or str(rid) in seen:
                raise ValueError(f"Row {i}: missing or repeated {key}={rid!r}")
            seen.add(str(rid))
        try:
            x = float(v)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"Row {i}: check {value}={v!r} and resolve units or missingness") from exc
        if not math.isfinite(x):
            raise ValueError(f"Row {i}: nonfinite {value}")
        values[name].append(x)
    if not values:
        raise ValueError("No analysis units retained. Explain the exclusions before continuing.")
    return dict(values)


def summarize(values):
    """Use only finite, already aligned observations. Do not drop missing rows implicitly."""
    result = {}
    for name, data in values.items():
        z = describe_series(data)
        if not z["n"] or z["n"] != len(data):
            raise ValueError(f"{name}: expected a nonempty, clean series")
        result[name] = {key:z[key] for key in ("n","mean","sd","q1","median","q3","min","max","iqr")}
        result[name]["outliers"] = z["iqr_outliers"]
    return result


def kruskal(values):
    """Tie-corrected independent-samples H, asymptotic p, rank epsilon squared."""
    arrays = [[float(x) for x in group] for group in values.values()]
    if len(arrays) < 2 or any(not g or not all(map(math.isfinite,g)) for g in arrays):
        raise ValueError("Need at least two nonempty groups of finite values")
    if min(map(min, arrays)) == max(map(max, arrays)):
        raise ValueError("All measurements tied. No rank contrast is estimable.")
    h, df, p, effect = _kw_stat(arrays)
    return dict(h=h, df=df, p=p, epsilon_squared=effect)


def _width(text):
    return sum(2 if east_asian_width(c) in "WFA" else 1 for c in str(text))


def _chart(groups, title, unit):
    """Horizontal dot and sample-SD plot. Singletons have no whiskers."""
    left = max(125, max(map(_width,groups))*10 + 36)
    span = max(480, _width(title)*10 - left, _width(unit)*10)
    width, height = left + span + 205, 128 + 51*len(groups)
    lo = min(z["mean"]-(z["sd"] or 0) for z in groups.values())
    hi = max(z["mean"]+(z["sd"] or 0) for z in groups.values())
    pad = (hi-lo)*.1 or max(abs(lo)*.05, 1)
    lo, hi = lo-pad, hi+pad
    def x(v):
        return left + span*(v-lo)/(hi-lo)
    font = "Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif"
    a = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="{font}" font-size="14" fill="#183249">',
         '<rect width="100%" height="100%" fill="white"/>',
         f'<text x="20" y="28" font-size="18" font-weight="bold">{escape(title)}</text>',
         '<text x="20" y="51">Mean ± 1 sample SD · whiskers omitted for n = 1</text>']
    ticks = [lo+(hi-lo)*i/4 for i in range(5)]
    digits = next((d for d in range(4,16) if len({f"{v:.{d}g}" for v in ticks})==5), 16)
    for v in ticks:
        a += [f'<path d="M{x(v):.2f} 67 V{height-58}" stroke="#D7E2EB"/>',
              f'<text x="{x(v):.2f}" y="{height-37}" text-anchor="middle">{v:.{digits}g}</text>']
    for i, (label,z) in enumerate(groups.items()):
        y, m, sd = 89+i*51, z["mean"], z["sd"]
        a.append(f'<text x="{left-20}" y="{y+5}" text-anchor="end">{escape(label)}</text>')
        if sd is not None:
            l,r = x(m-sd), x(m+sd)
            a.append(f'<path d="M{l:.3f} {y} H{r:.3f} M{l:.3f} {y-6} v12 M{r:.3f} {y-6} v12" stroke="#355976" stroke-width="2.5" fill="none"/>')
        a += [f'<circle cx="{x(m):.3f}" cy="{y}" r="6" fill="#007778" stroke="white" stroke-width="1.5"/>',
              f'<text x="{left+span+18}" y="{y+5}">{m:.5g}  (n={z["n"]})</text>']
    a.append(f'<text x="{left+span/2}" y="{height-10}" text-anchor="middle">{escape(unit)}</text></svg>')
    return "\n".join(a)


class Study:
    """Keep cleaning and scientific decisions in the caller's native Python."""
    def __init__(self, entry, src=None, work=None):
        self.entry = Path(entry).resolve()
        self.out = self.entry.parent
        self.src = Path(src or _input(self.out)).resolve()
        self.work = Path(work or self.out.parent/"work").resolve()
        self.case = json.loads((self.src/"case.json").read_text(encoding="utf-8-sig"))
        self.stages, self.paths, self.table = [], {}, ""
        self._used = {"result.json", EVIDENCE}
        dest = self.out/"result.json"
        old = json.loads(dest.read_text(encoding="utf-8-sig")) if dest.is_file() else None
        if old is not None and old.get("case_id") != self.case["case_id"]:
            raise ValueError("Different case_id. Use a separate output directory.")
        inputs = _sources(self.src)
        self.mark(1, "inputs and code", inputs + sorted(self.out.glob("*.py")))
        self.sources = [{"file":p.relative_to(self.src).as_posix(),"sha256":a["sha256"]}
                        for p,a in zip(inputs,self.stages[0]["files"])]
        self.pending = dict(case_id=self.case["case_id"], status="partial", sources=self.sources,
                            change_records=[], script_path=self.entry.name,
                            uncertainty=["Run incomplete. Inspect the last checkpoint and error before using any prior artifacts."])
        if old and old.get("status") != "partial":
            _json(self.work/"previous_result.json",old)
        _json(dest,self.pending)

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        if kind is not None and self.stages[-1]["stage"] != 5:
            last = self.stages[-1]["name"]
            self.pending["uncertainty"].append(f"Stopped after {last}. {kind.__name__}: {error}")
            _json(self.out/"result.json", self.pending)

    def csv(self, name, *, delimiter=None, encoding="utf-8-sig"):
        sep = delimiter or ("\t" if str(name).lower().endswith(".tsv") else ",")
        with _inside(self.src,name).open(encoding=encoding,newline="") as f:
            reader = csv.DictReader(f,delimiter=sep)
            fields = reader.fieldnames or []
            if not fields or len(set(fields)) != len(fields) or not all(h.strip() for h in fields):
                raise ValueError(f"Missing or repeated headers in {name}")
            rows = list(reader)
            if any(None in r or None in r.values() for r in rows):
                raise ValueError(f"Ragged rows in {name}. Inspect source lines before analysis.")
            return rows

    def _target(self, name):
        p = _inside(self.out,name)
        rel = p.relative_to(self.out).as_posix()
        if rel in self._used or p.suffix.lower()==".py":
            raise ValueError(f"Output name conflict: {name}")
        self._used.add(rel)
        p.parent.mkdir(parents=True,exist_ok=True)
        return p

    def write_csv(self, name, rows):
        rows = list(rows)
        if not rows or any(r.keys()!=rows[0].keys() for r in rows):
            raise ValueError(f"Expected nonempty consistent records for {name}")
        path = self._target(name)
        with path.open("w",encoding="utf8",newline="") as f:
            w = csv.DictWriter(f,fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        return path

    def mark(self, stage, name, paths, **counts):
        paths = list(paths)
        files = []
        for path in paths:
            p = Path(path).resolve()
            raw = p.is_relative_to(self.src)
            rel = p.relative_to(self.src if raw else self.out).as_posix()
            files.append(dict(root="input" if raw else "output", path=rel))
        r = checkpoint(self.work,stage,name,artifacts=paths,allow_empty=stage==1,**counts)["record"]
        for item, artifact in zip(files,r["artifacts"]):
            item["sha256"] = artifact["sha256"]
        self.stages.append(dict(stage=stage, name=name, files=files, **counts))

    def grouped(self, rows, *, by, value, unit, n_in, rule, key=None, title=None,
                clean="clean.csv", table="groups.csv", figure="means.svg"):
        rows = list(rows)
        self.values = _measured(rows,by,value,key)
        groups = summarize(self.values)
        self._expected = json.loads(json.dumps(groups,allow_nan=False))
        self.mark(2,"clean",[self.write_csv(clean,rows)],n_in=n_in,n_out=len(rows),note=rule)
        stats = [dict(group=k,unit=unit,**v) for k,v in groups.items()]
        self.mark(3,"summarize",[self.write_csv(table,stats)],n_in=len(rows),n_out=len(rows))
        self.paths = dict(clean_path=clean)
        self.table = f"|Group|n|Mean ({unit})|Sample SD|Median|Q1|Q3|Outside 1.5 IQR|\n|---|---:|---:|---:|---:|---:|---:|---:|"
        for label,z in groups.items():
            fmt = lambda k: "NA" if z[k] is None else f"{z[k]:.6f}"
            cells = [label.replace("|",r"\|"),str(z["n"]),*map(fmt,("mean","sd","median","q1","q3")),str(z["outliers"])]
            self.table += "\n|" + "|".join(cells) + "|"
        if figure:
            p = self._target(figure)
            p.write_text(_chart(groups,title or f"{value} by {by}",unit),encoding="utf8")
            self.mark(4,"mean and sample SD",[p])
            self.paths["figure_path"] = figure
        return groups

    def finish(self, result, text, report="report.md", *, exact=False, extras=()):
        """Merge caller fields last, or use an exact contract verbatim."""
        defaults = dict(case_id=self.case["case_id"],status="success",sources=self.sources,
                        report_path=report,script_path=self.entry.name,**self.paths)
        obj = result if exact else {**defaults,**result}
        if obj.get("case_id") != self.case["case_id"]:
            raise ValueError("case_id differs from input")
        supplied = obj.get("groups")
        expected = getattr(self,"_expected",None)
        if not exact and expected and isinstance(supplied,dict) and supplied.keys()==expected.keys():
            for group,values in supplied.items():
                if isinstance(values,dict):
                    for k in values.keys() & expected[group].keys():
                        a, b = values[k], expected[group][k]
                        if a != b and (type(a) not in (int,float) or b is None or not math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-12)):
                            raise ValueError(f"{group}.{k} differs from the computed table. Use full precision or a distinct contract key.")
        report_path = self._target(report)
        report_path.write_text(text,encoding="utf8")
        try:
            _json(self.out/"result.json",obj)
            self.mark(5,"report and result",[report_path,self.out/"result.json",
                                            *(_inside(self.out,x) for x in extras)])
            _json(self.out/EVIDENCE,dict(format="study/1",python=platform.python_version(),
                                        entry=self.entry.name,stages=self.stages,
                                        completed=[r["stage"] for r in self.stages]))
        except Exception:
            _json(self.out/"result.json",self.pending)
            raise
        return obj


def verify(out, src=None):
    """Portable integrity check only. No script execution or scientific inference."""
    out = Path(out).resolve()
    roots = {"input":Path(src or _input(out)).resolve(),"output":out}
    errors, first = [], None
    try:
        receipt = json.loads((out/EVIDENCE).read_text(encoding="utf8"))
        stages = [r["stage"] for r in receipt["stages"]]
        if (receipt["format"]!="study/1" or stages != sorted(set(stages)) or not {1,5} <= set(stages)
                or stages != receipt.get("completed",stages) or any(not r["files"] for r in receipt["stages"])):
            raise ValueError("Unrecognized or incomplete evidence")
        tracked = set()
        for row in receipt["stages"]:
            for f in row["files"]:
                tracked.add((f["root"],f["path"]))
                p = _inside(roots[f["root"]],f["path"])
                if not p.is_file() or sha256_file(p)!=f["sha256"]:
                    first = min(first or 5,row["stage"])
                    errors.append(f"Stage {row['stage']}: changed or missing {f['root']}/{f['path']}")
        if ("output","result.json") not in tracked or ("output",receipt["entry"]) not in tracked:
            raise ValueError("Missing result or entry record")
        for p in _sources(roots["input"]):
            rel = p.relative_to(roots["input"]).as_posix()
            if ("input",rel) not in tracked:
                first = 1
                errors.append(f"Stage 1: new input/{rel}")
    except (OSError, KeyError, TypeError, ValueError) as e:
        first, errors = 1, [f"Cannot verify {EVIDENCE}: {e}"]
    return dict(ok=not errors, resume_stage=first, errors=errors)


if __name__ == "__main__":
    check = verify(Path(__file__).parent,sys.argv[1] if len(sys.argv)>1 else None)
    print(json.dumps(check))
    sys.exit(int(not check["ok"]))
