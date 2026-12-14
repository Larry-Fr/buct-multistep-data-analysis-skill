#!/usr/bin/env python3
"""Pure-stdlib media probe: PNG inverse-filter, PDF EOF, SVG, palette, stderr, and Python AST."""
from __future__ import annotations

import ast, importlib.util, math, re, shutil, struct, subprocess, zlib
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
SAFE_CJK_FAMILIES = ("noto sans cjk", "source han sans", "wenquanyi", "microsoft yahei", "simhei", "pingfang", "droid sans fallback")
GLYPH_MISSING_RE = re.compile(r"(?:Glyph\s+\d+[^\r\n]*missing\s+from\s+font[^\r\n]*|UserWarning:\s*Glyph[^\r\n]*|findfont:\s*Font\s+family[^\r\n]*not\s+found[^\r\n]*)", re.IGNORECASE)
CSS_NAMED_COLORS = {
    "white": "#FFFFFF", "black": "#000000", "red": "#FF0000", "green": "#008000", "blue": "#0000FF",
    "gray": "#808080", "grey": "#808080", "yellow": "#FFFF00", "orange": "#FFA500", "purple": "#800080",
    "cyan": "#00FFFF", "navy": "#000080", "teal": "#008080", "silver": "#C0C0C0", "maroon": "#800000",
    "olive": "#808000", "lime": "#00FF00", "aqua": "#00FFFF", "fuchsia": "#FF00FF", "magenta": "#FF00FF",
}

def strip_ns(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag

def get_href(elem: ET.Element) -> str | None:
    return elem.attrib.get("href") or elem.attrib.get(XLINK_HREF)

def norm_hex(color: str | None) -> str | None:
    if not color:
        return None
    c = color.strip().lower()
    if not c or c in ("none", "transparent", "currentcolor", "inherit", "initial", "unset") or c.startswith("url("):
        return None
    if c in CSS_NAMED_COLORS:
        return CSS_NAMED_COLORS[c]
    if c.startswith("#"):
        h = c[1:]
        if len(h) in (3, 4) and all(ch in "0123456789abcdef" for ch in h):
            return None if (len(h) == 4 and h[3] == "0") else "#" + "".join(ch * 2 for ch in h[:3]).upper()
        if len(h) in (6, 8) and all(ch in "0123456789abcdef" for ch in h):
            return None if (len(h) == 8 and h[6:8] == "00") else "#" + h[:6].upper()
        return None
    if m := re.match(r"rgba?\(\s*([^)]+)\s*\)", c):
        parts = [p.strip() for p in m.group(1).split(",")]
        if len(parts) >= 3:
            if len(parts) == 4:
                try:
                    if float(parts[3]) <= 0:
                        return None
                except ValueError:
                    pass
            try:
                rgb = [max(0, min(255, round(float(p[:-1]) * 2.55) if p.endswith("%") else round(float(p)))) for p in parts[:3]]
                return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
            except ValueError:
                return None
    return None

def parse_inline_style(style_str: str) -> dict[str, str]:
    return {k.strip().lower(): v.strip() for item in (style_str or "").split(";") if ":" in item for k, v in [item.split(":", 1)]}

def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    return (int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16))

def _luminance(rgb: tuple[int, int, int]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

def check_palette_accessibility(hex_colors: list[str]) -> list[str]:
    advisories: list[str] = []
    vivid = [(hx, rgb) for hx in dict.fromkeys(hex_colors) if isinstance(hx, str) and len(hx) == 7 and hx.startswith("#") and max(rgb := _hex_to_rgb(hx)) - min(rgb) >= 40]
    reds = [hx for hx, (r, g, b) in vivid if r >= 170 and g <= 90 and b <= 90]
    greens = [hx for hx, (r, g, b) in vivid if g >= 120 and r <= 90 and b <= 100]
    if reds and greens:
        advisories.append(f"High-risk red-green pairing detected ({reds[0]} + {greens[0]}); prefer Okabe-Ito or Viridis.")
    if 2 <= len(vivid) <= 8:
        lums = sorted((_luminance(rgb), hx) for hx, rgb in vivid)
        close_pairs = [f"{lums[i][1]}/{lums[i+1][1]}" for i in range(len(lums) - 1) if abs(lums[i + 1][0] - lums[i][0]) < 12.0]
        if len(close_pairs) >= 2:
            advisories.append(f"Multiple series share near-identical grayscale luminance ({', '.join(close_pairs[:3])}); ensure marker/linestyle redundancy.")
    return advisories

def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)

def read_png_dimensions(path: Path | str) -> tuple[int, int] | None:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if len(data) < 33 or data[:8] != PNG_MAGIC or data[12:16] != b"IHDR" or struct.unpack(">I", data[8:12])[0] < 13:
        return None
    w, h = struct.unpack(">II", data[16:24])
    return (w, h) if w > 0 and h > 0 else None

def _summarize_pixels(w: int, h: int, get_rgba, dpi: tuple[int, int] | None = None) -> dict[str, Any]:
    step = max(1, int(math.sqrt((w * h) / 4000)))
    while (math.ceil(w / step) * math.ceil(h / step)) > 4000:
        step += 1
    border: Counter[tuple[int, int, int]] = Counter()
    for x in range(0, w, step):
        for y in (0, h - 1):
            r, g, b, a = get_rgba(x, y)
            if a >= 128:
                border[(r, g, b)] += 1
    for y in range(0, h, step):
        for x in (0, w - 1):
            r, g, b, a = get_rgba(x, y)
            if a >= 128:
                border[(r, g, b)] += 1
    bg = border.most_common(1)[0][0] if border else (255, 255, 255)
    buckets, sampled, non_bg = {}, 0, 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            r, g, b, a = get_rgba(x, y)
            if a < 128:
                continue
            sampled += 1
            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 36:
                non_bg += 1
            if (r > 240 and g > 240 and b > 240) or (r < 20 and g < 20 and b < 20):
                continue
            acc = buckets.setdefault((r >> 4, g >> 4, b >> 4), [0, 0, 0, 0])
            acc[0] += r; acc[1] += g; acc[2] += b; acc[3] += 1
    top = sorted(buckets.values(), key=lambda v: v[3], reverse=True)[:8]
    palette = [f"#{v[0] // v[3]:02X}{v[1] // v[3]:02X}{v[2] // v[3]:02X}" for v in top]
    non_bg_ratio = round(non_bg / max(1, sampled), 4)
    bg_is_blank = (bg[0] > 240 and bg[1] > 240 and bg[2] > 240) or (bg[0] < 20 and bg[1] < 20 and bg[2] < 20)
    blank_or_corrupt = bool(sampled == 0 or (bg_is_blank and non_bg_ratio < 0.005))
    return {"probe_status": "ok", "width": w, "height": h, "aspect_ratio": round(w / h, 3), "dpi_x": dpi[0] if dpi else None, "dpi_y": dpi[1] if dpi else None, "background_hex": f"#{bg[0]:02X}{bg[1]:02X}{bg[2]:02X}", "palette_hex_top": palette, "non_bg_ratio": non_bg_ratio, "blank_or_corrupt": blank_or_corrupt, "palette_advisories": check_palette_accessibility(palette)}

def _decode_png_stdlib(data: bytes) -> dict[str, Any]:
    if len(data) < 33 or data[:8] != PNG_MAGIC:
        return {"probe_status": "invalid", "blank_or_corrupt": True, "reason": "not a valid PNG file"}
    pos, plte, trns, idat, dpi, w, h, bd, ct, il = 8, [], b"", [], None, 0, 0, 0, 0, 0
    while pos + 8 <= len(data):
        ln, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if ctype == b"IHDR" and len(chunk) >= 13:
            w, h, bd, ct, _, _, il = struct.unpack(">IIBBBBB", chunk[:13])
        elif ctype == b"PLTE":
            plte = [(chunk[i], chunk[i + 1], chunk[i + 2]) for i in range(0, len(chunk) - 2, 3)]
        elif ctype == b"tRNS":
            trns = chunk
        elif ctype == b"pHYs" and len(chunk) >= 9:
            px_u, py_u, unit = struct.unpack(">IIB", chunk[:9])
            if unit == 1 and px_u > 0 and py_u > 0:
                dpi = (round(px_u * 0.0254), round(py_u * 0.0254))
        elif ctype == b"IDAT":
            idat.append(chunk)
        elif ctype == b"IEND":
            break
    if w <= 0 or h <= 0 or not idat:
        return {"probe_status": "invalid", "blank_or_corrupt": True, "reason": "invalid PNG header or missing IDAT"}
    if il != 0 or bd != 8 or ct not in (0, 2, 3, 4, 6):
        return {"probe_status": "skipped", "width": w, "height": h, "dpi_x": dpi[0] if dpi else None, "dpi_y": dpi[1] if dpi else None, "blank_or_corrupt": False, "reason": f"unsupported PNG mode (bd={bd}, ct={ct}, il={il})"}
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        return {"probe_status": "invalid", "width": w, "height": h, "blank_or_corrupt": True, "reason": f"zlib error: {exc}"}
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    stride = w * bpp
    if len(raw) < h * (stride + 1):
        return {"probe_status": "invalid", "width": w, "height": h, "blank_or_corrupt": True, "reason": "truncated IDAT"}
    rows, prev, idx = [], bytes(stride), 0
    for _ in range(h):
        ft, ln_arr = raw[idx], bytearray(raw[idx + 1:idx + 1 + stride])
        idx += 1 + stride
        if ft == 1:
            for x in range(bpp, stride):
                ln_arr[x] = (ln_arr[x] + ln_arr[x - bpp]) & 0xFF
        elif ft == 2:
            for x in range(stride):
                ln_arr[x] = (ln_arr[x] + prev[x]) & 0xFF
        elif ft == 3:
            for x in range(stride):
                ln_arr[x] = (ln_arr[x] + (((ln_arr[x - bpp] if x >= bpp else 0) + prev[x]) >> 1)) & 0xFF
        elif ft == 4:
            for x in range(stride):
                ln_arr[x] = (ln_arr[x] + _paeth(ln_arr[x - bpp] if x >= bpp else 0, prev[x], prev[x - bpp] if x >= bpp else 0)) & 0xFF
        prev = bytes(ln_arr)
        rows.append(prev)
    tg = trns[1] if (ct == 0 and len(trns) >= 2) else None
    trgb = (trns[1], trns[3], trns[5]) if (ct == 2 and len(trns) >= 6) else None
    def get_rgba(x: int, y: int) -> tuple[int, int, int, int]:
        row, o = rows[y], x * bpp
        if ct == 0:
            v = row[o]; return (v, v, v, 0 if tg == v else 255)
        if ct == 2:
            rgb = (row[o], row[o + 1], row[o + 2]); return (*rgb, 0 if trgb == rgb else 255)
        if ct == 3:
            pi = row[o]; return (*(plte[pi] if pi < len(plte) else (0, 0, 0)), trns[pi] if pi < len(trns) else 255)
        return (row[o], row[o], row[o], row[o + 1]) if ct == 4 else (row[o], row[o + 1], row[o + 2], row[o + 3])
    return _summarize_pixels(w, h, get_rgba, dpi=dpi)

def probe_png(path: Path | str) -> dict[str, Any]:
    p = Path(path)
    if not p.exists() or p.stat().st_size == 0:
        return {"probe_status": "invalid", "blank_or_corrupt": True, "reason": "file missing or empty"}
    res = _decode_png_stdlib(p.read_bytes())
    res["decoder"] = "stdlib"
    return res

def probe_pdf(path: Path | str) -> dict[str, Any]:
    p = Path(path)
    if not p.exists() or p.stat().st_size == 0:
        return {"valid": False, "reason": "file missing or empty"}
    raw = p.read_bytes()
    has_hdr, has_eof = raw.startswith(b"%PDF-"), (b"%%EOF" in raw[-1024:]) or raw.rstrip().endswith(b"%%EOF")
    valid = has_hdr and has_eof and len(raw) >= 128
    return {"valid": valid, "size_bytes": len(raw), "has_header": has_hdr, "has_eof": has_eof, "estimated_pages": len(re.findall(rb"/Type\s*/Page\b", raw)), "has_type3_fonts": bool(re.search(rb"/Subtype\s*/Type3\b", raw)), "reason": None if valid else ("missing %PDF- header" if not has_hdr else ("missing %%EOF tail marker" if not has_eof else "file too small"))}

def _parse_num_unit(val: str | None) -> float | None:
    m = re.match(r"^\s*([+-]?\d+(?:\.\d+)?)\s*(px|pt|mm|cm|in)?\s*$", val or "", re.I)
    return float(m.group(1)) if m and float(m.group(1)) > 0 else None

def probe_svg(path: Path | str) -> dict[str, Any]:
    info: dict[str, Any] = {"valid": False, "error": None, "dangling_refs": [], "fonts": [], "has_cjk_text": False, "has_safe_cjk_font": False, "effective_colors": [], "palette_advisories": [], "text_count": 0, "geometry_issues": []}
    try:
        root = ET.fromstring(Path(path).read_text(encoding="utf-8-sig"))
    except Exception as exc:
        info["error"] = str(exc)
        return info
    root_tag, vb = strip_ns(root.tag), root.attrib.get("viewBox")
    w, h = _parse_num_unit(root.attrib.get("width")), _parse_num_unit(root.attrib.get("height"))
    vb_ok, vb_box = False, (0.0, 0.0, w or 0.0, h or 0.0)
    if vb and len(re.split(r"[\s,]+", vb.strip())) == 4:
        try:
            parts = [float(x) for x in re.split(r"[\s,]+", vb.strip())]
            if parts[2] > 0 and parts[3] > 0:
                vb_ok, vb_box = True, (parts[0], parts[1], parts[2], parts[3])
        except ValueError:
            pass
    info["valid"] = root_tag == "svg" and (vb_ok or (w is not None and h is not None))
    id_set, refs, fonts, colors, texts, geom = set(), [], [], [], [], []
    for elem in root.iter():
        tag = strip_ns(elem.tag)
        if eid := elem.attrib.get("id"):
            id_set.add(eid)
        href = get_href(elem)
        if href and href.startswith("#") and tag == "use":
            refs.append(href[1:])
        for aval in elem.attrib.values():
            refs.extend(re.findall(r"url\(\s*#([^)\s]+)\s*\)", aval))
        st = parse_inline_style(elem.attrib.get("style", ""))
        if ff := (elem.attrib.get("font-family") or st.get("font-family")):
            fonts.append(ff.strip())
        for cname in ("fill", "stroke"):
            if hx := norm_hex(elem.attrib.get(cname) or st.get(cname)):
                colors.append(hx)
        if tag == "text" and (txt := "".join(elem.itertext()).strip()):
            texts.append(txt)
            if CJK_RE.search(txt):
                info["has_cjk_text"] = True
            if vb_box[2] > 0 and vb_box[3] > 0 and not elem.attrib.get("transform"):
                px, py = _parse_num_unit(elem.attrib.get("x")), _parse_num_unit(elem.attrib.get("y"))
                if px is not None and py is not None and (px < vb_box[0] - 15 or px > vb_box[0] + vb_box[2] + 15 or py < vb_box[1] - 15 or py > vb_box[1] + vb_box[3] + 15):
                    geom.append(f"text outside viewBox ({px:.0f},{py:.0f}): {txt[:20]}")
    uniq_fonts, uniq_colors = list(dict.fromkeys(fonts)), sorted(set(colors))
    info.update({"dangling_refs": sorted(set(r for r in refs if r not in id_set)), "fonts": uniq_fonts, "has_safe_cjk_font": any(sf in f.lower() for f in uniq_fonts for sf in SAFE_CJK_FAMILIES), "effective_colors": uniq_colors, "palette_advisories": check_palette_accessibility(uniq_colors), "text_count": len(texts), "geometry_issues": geom[:8]})
    return info

def inspect_media_file(path: Path | str) -> dict[str, Any]:
    """Unified media inspector returning {path, kind, ok, errors, warnings, meta}."""
    p = Path(path)
    kind = {".png": "png", ".pdf": "pdf", ".svg": "svg"}.get(p.suffix.lower(), "unknown")
    errors, warnings = [], []
    if not p.exists() or p.stat().st_size == 0:
        return {"path": str(p), "kind": kind, "ok": False, "errors": ["file missing or empty"], "warnings": [], "meta": {}}
    if kind == "png":
        meta = probe_png(p)
        if meta.get("probe_status") == "invalid":
            errors.append(meta.get("reason") or "invalid PNG")
        if meta.get("blank_or_corrupt"):
            errors.append("blank_or_corrupt")
        if isinstance(meta.get("dpi_x"), int) and meta["dpi_x"] < 150:
            warnings.append(f"low PNG DPI ({meta['dpi_x']}x{meta['dpi_y']}); prefer >=300")
        warnings.extend(meta.get("palette_advisories") or [])
    elif kind == "pdf":
        meta = probe_pdf(p)
        if not meta.get("valid"):
            errors.append(meta.get("reason") or "invalid PDF")
        if meta.get("has_type3_fonts"):
            warnings.append("PDF contains Type3 bitmap fonts; prefer pdf.fonttype=42")
    elif kind == "svg":
        meta = probe_svg(p)
        if not meta.get("valid"):
            errors.append(meta.get("error") or "invalid SVG structure or missing viewBox/dimensions")
        if meta.get("dangling_refs"):
            errors.append(f"dangling SVG #id refs: {', '.join(meta['dangling_refs'][:5])}")
        warnings.extend(meta.get("geometry_issues") or [])
        warnings.extend(meta.get("palette_advisories") or [])
        if meta.get("has_cjk_text") and not meta.get("has_safe_cjk_font"):
            warnings.append("SVG contains CJK text without a known CJK-safe font family")
    else:
        meta = {"size_bytes": p.stat().st_size}
        errors.append(f"unsupported media extension: {p.suffix.lower() or '(none)'}")
    return {"path": str(p), "kind": kind, "ok": len(errors) == 0, "errors": list(dict.fromkeys(errors)), "warnings": list(dict.fromkeys(warnings)), "meta": meta}

def probe_stderr_log(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0).strip() for m in GLYPH_MISSING_RE.finditer(text or "")))[:15]

def probe_py_script(path: Path | str, text: str) -> dict[str, Any]:
    p = Path(path)
    try:
        tree = ast.parse(text, filename=p.name)
    except SyntaxError as exc:
        return {"syntax_ok": False, "error": f"{exc.msg} (line {exc.lineno})", "has_plot_or_write": False, "advisories": []}
    calls = {n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, (ast.Attribute, ast.Name))}
    plot_tokens = {"savefig", "plot", "scatter", "bar", "barh", "boxplot", "violinplot", "hist", "imshow", "heatmap", "subplots", "write_text", "write_bytes", "open"}
    advisories = []
    if calls & {"load_iris", "load_wine", "load_dataset"}:
        advisories.append(f"{p.name}: calls built-in dataset loader; read /input/ files instead.")
    if ("savefig" in calls or "matplotlib" in text) and "pdf.fonttype" not in text and ".pdf" in text:
        advisories.append(f"{p.name}: exports PDF without explicit pdf.fonttype=42 setting.")
    if ("savefig" in calls or "matplotlib" in text) and "dpi" not in text and ".png" in text:
        advisories.append(f"{p.name}: exports PNG without explicit dpi>=300 setting.")
    return {"syntax_ok": True, "error": None, "has_plot_or_write": bool(calls & plot_tokens), "advisories": advisories}

def probe_fonts_and_renderers() -> dict[str, Any]:
    renderers = (["cairosvg"] if importlib.util.find_spec("cairosvg") is not None else []) + [t for t in ("rsvg-convert", "inkscape", "resvg", "chromium", "google-chrome") if shutil.which(t)]
    cjk_fonts: list[str] = []
    if shutil.which("fc-list"):
        try:
            out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=5).stdout.lower()
            cjk_fonts = [fam for fam in ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei", "Microsoft YaHei", "SimHei", "DejaVu Sans", "Liberation Sans", "Arial") if fam.lower() in out]
        except Exception:
            pass
    return {"renderers": renderers, "best_renderer": renderers[0] if renderers else None, "cjk_fonts": cjk_fonts, "recommended_font_family": ", ".join(dict.fromkeys(cjk_fonts + ["Noto Sans CJK SC", "DejaVu Sans", "Liberation Sans", "Arial", "sans-serif"]))}
