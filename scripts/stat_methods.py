#!/usr/bin/env python3
"""Pure-stdlib statistical primitives with optional scipy acceleration (seed=42 deterministic)."""
from __future__ import annotations
import math, random
from collections import Counter
from typing import Any, Sequence
try:
    from scipy import stats as sp_stats  # type: ignore
    HAS_SCIPY = True
except Exception:
    sp_stats, HAS_SCIPY = None, False
def _sf(x: Any) -> float | None:
    if x is None or isinstance(x, bool):
        return None
    try:
        return fx if math.isfinite(fx := float(x)) else None
    except (TypeError, ValueError):
        return None
def _clean(vals: Sequence[Any]) -> list[float]:
    return [fx for v in vals if (fx := _sf(v)) is not None]
def _clamp_p(p: float) -> float:
    return 1.0 if not math.isfinite(p) else max(0.0, min(1.0, float(p)))
def _quantile(s: Sequence[float], q: float) -> float:
    pos, lo = q * (len(s) - 1), int(q * (len(s) - 1))
    return s[lo] + (pos - lo) * (s[min(len(s) - 1, lo + 1)] - s[lo])
def _mean_sd(xs: Sequence[float]) -> tuple[float, float]:
    n, m = len(xs), math.fsum(xs) / len(xs)
    if n < 2:
        return m, 0.0
    diffs = [x - m for x in xs]
    sc = max((abs(d) for d in diffs), default=0.0)
    return (m, 0.0) if sc <= 0.0 else (m, sc * math.sqrt(max(0.0, math.fsum((d / sc) ** 2 for d in diffs) / (n - 1))))
def _betacf(a: float, b: float, x: float) -> float:
    fp, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 / (v if abs(v := 1.0 - qab * x / qap) >= fp else fp)
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 / (v if abs(v := 1.0 + aa * d) >= fp else fp)
            c = v if abs(v := 1.0 + aa / (c if abs(c) >= fp else fp)) >= fp else fp
            h *= d * c
        if abs(d * c - 1.0) < 3e-12:
            break
    return h
def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0 or x >= 1.0:
        return 0.0 if x <= 0.0 else 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    return _clamp_p(bt * _betacf(a, b, x) / a if x < (a + 1.0) / (a + b + 2.0) else 1.0 - bt * _betacf(b, a, 1.0 - x) / b)
def _gammaincc(a: float, x: float) -> float:
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        ap, summ, delv = a, 1.0 / a, 1.0 / a
        for _ in range(200):
            ap += 1.0; delv *= x / ap; summ += delv
            if abs(delv) < abs(summ) * 3e-12:
                break
        return _clamp_p(1.0 - summ * math.exp(-x + a * math.log(x) - math.lgamma(a)))
    b, c, d, fp = x + 1.0 - a, 1e300, 1.0 / max(1e-300, x + 1.0 - a), 1e-300
    h = d
    for i in range(1, 201):
        an, b = -i * (i - a), b + 2.0
        d = 1.0 / (v if abs(v := an * d + b) >= fp else fp)
        c = v if abs(v := b + an / c) >= fp else fp
        h *= d * c
        if abs(d * c - 1.0) < 3e-12:
            break
    return _clamp_p(math.exp(-x + a * math.log(x) - math.lgamma(a)) * h)
def _t_p_two(t_abs: float, df: float) -> float:
    return 1.0 if df <= 0.0 or not math.isfinite(t_abs) else _betainc(df * 0.5, 0.5, df / (df + t_abs * t_abs))
def _f_p(f_stat: float, df1: float, df2: float) -> float:
    return 1.0 if f_stat <= 0.0 or df1 <= 0.0 or df2 <= 0.0 else _betainc(df2 * 0.5, df1 * 0.5, df2 / (df2 + df1 * f_stat))
def _chi2_p(x: float, df: float) -> float:
    return 1.0 if x <= 0.0 or df <= 0.0 else _gammaincc(df * 0.5, x * 0.5)
def _norm_p_two(z_abs: float) -> float:
    return _clamp_p(math.erfc(abs(z_abs) / math.sqrt(2.0)))
def _t_crit(df: float, level: float = 0.95) -> float:
    target, lo, hi = 1.0 - level, 0.0, 1000.0
    for _ in range(64):
        lo, hi = (mid, hi) if _t_p_two((mid := 0.5 * (lo + hi)), df) > target else (lo, mid)
    return 0.5 * (lo + hi)
def _ranks_with_ties(vals: Sequence[float]) -> tuple[list[float], float]:
    mid, tie_sum, offset = {}, 0, 0
    for x, count in sorted(Counter(vals).items()):
        mid[x] = offset + (count + 1) / 2
        tie_sum += count**3 - count
        offset += count
    return [mid[x] for x in vals], tie_sum
def _none_test(note: str, **extra: Any) -> dict[str, Any]:
    return {"method": "none", "statistic": None, "df": None, "p_value": None, "effect_size": None, "effect_metric": "none", "ci_low": None, "ci_high": None, "ci_level": 0.95, "engine": "stdlib", "note": note, **extra}
def describe_series(vals: Sequence[Any], unit: str = "") -> dict[str, Any]:
    """Compute descriptive statistics and IQR outlier count."""
    xs = _clean(vals)
    if not (n := len(xs)):
        return {"n": 0, "mean": None, "sd": None, "median": None, "q1": None, "q3": None, "iqr": None, "min": None, "max": None, "skewness": None, "iqr_outliers": 0, "unit": unit, "note": "empty sample"}
    s, (m, sd) = sorted(xs), _mean_sd(xs)
    med, q1, q3 = _quantile(s, 0.5), _quantile(s, 0.25), _quantile(s, 0.75)
    iqr, diffs = q3 - q1, [x - m for x in s]
    sc = max((abs(d) for d in diffs), default=0.0)
    skew = (0.0 if sc <= 0.0 else (math.fsum((d / sc) ** 3 for d in diffs) / n) / ((math.fsum((d / sc) ** 2 for d in diffs) / n) ** 1.5)) if n >= 3 else None
    out = {"n": n, "mean": m, "sd": sd if n >= 2 else None, "median": med, "q1": q1, "q3": q3, "iqr": iqr, "min": s[0], "max": s[-1], "skewness": skew, "iqr_outliers": sum(1 for x in s if x < q1 - 1.5 * iqr or x > q3 + 1.5 * iqr) if n >= 4 else 0, "unit": unit}
    return {**out, "note": "n < 2: sd undefined"} if n < 2 else out
def check_normality(vals: Sequence[Any]) -> dict[str, Any]:
    """Check normality via Shapiro-Wilk (scipy) or Jarque-Bera (stdlib)."""
    xs = _clean(vals)
    if (n := len(xs)) < 3 or max(xs) == min(xs):
        return {"method": "none", "statistic": 0.0 if n >= 3 else None, "p_value": None, "passed": None, "engine": "stdlib", "note": f"n={n} < 3: skipped" if n < 3 else "zero variance: skipped"}
    if HAS_SCIPY and n <= 5000:
        stat, p = sp_stats.shapiro(xs)
        return {"method": "shapiro_wilk", "statistic": float(stat), "p_value": (pv := _clamp_p(float(p))), "passed": pv >= 0.05, "engine": "scipy", "note": ""}
    m = math.fsum(xs) / n
    diffs = [x - m for x in xs]
    if (scale := max((abs(d) for d in diffs), default=0.0)) <= 0.0 or not math.isfinite(scale):
        return {"method": "none", "statistic": 0.0, "p_value": None, "passed": None, "engine": "stdlib", "note": "zero or non-finite variance: skipped"}
    m2, m3, m4 = (math.fsum((d / scale) ** k for d in diffs) / n for k in (2, 3, 4))
    if m2 <= 0.0 or not (math.isfinite(m2) and math.isfinite(m3) and math.isfinite(m4)):
        return {"method": "none", "statistic": 0.0, "p_value": None, "passed": None, "engine": "stdlib", "note": "non-finite moments: skipped"}
    jb = (n / 6.0) * ((m3 / (m2 ** 1.5)) ** 2 + 0.25 * ((m4 / (m2 ** 2)) - 3.0) ** 2)
    return {"method": "jarque_bera", "statistic": jb, "p_value": (pv := _chi2_p(jb, 2.0)), "passed": pv >= 0.05, "engine": "stdlib", "note": "Jarque-Bera has low power for n < 20" if n < 20 else ""}
def check_homogeneity(groups: Sequence[Sequence[Any]]) -> dict[str, Any]:
    """Brown-Forsythe median-centered Levene F test for variance homogeneity."""
    gs = [_clean(g) for g in groups]
    if len(gs) < 2 or any(len(g) < 2 for g in gs):
        return {"method": "brown_forsythe", "statistic": None, "df1": None, "df2": None, "p_value": None, "passed": None, "engine": "stdlib", "note": "requires >= 2 groups with n >= 2"}
    medians = [_quantile(sorted(g), 0.5) for g in gs]
    zs = [[abs(x - med) for x in g] for g, med in zip(gs, medians)]
    flat = [x for z in zs for x in z]
    if (sc := max(flat, default=0.0)) <= 0.0:
        return {"method": "brown_forsythe", "statistic": None, "df1": len(gs) - 1, "df2": len(flat) - len(gs), "p_value": None, "passed": None, "engine": "stdlib", "note": "zero within-group dispersion"}
    zs = [[x / sc for x in z] for z in zs]
    n_tot, grand = len(flat), math.fsum(x for z in zs for x in z) / len(flat)
    ss_b, ss_w = _sums_of_squares(zs, grand)
    df1, df2 = len(gs) - 1, n_tot - len(gs)
    if ss_w <= 1e-30:
        return {"method": "brown_forsythe", "statistic": None, "df1": df1, "df2": df2, "p_value": None, "passed": None, "engine": "stdlib", "note": "zero within-group dispersion"}
    f_stat = (ss_b / df1) / (ss_w / df2)
    return {"method": "brown_forsythe", "statistic": f_stat, "df1": df1, "df2": df2, "p_value": (pv := _f_p(f_stat, df1, df2)), "passed": pv >= 0.05, "engine": "stdlib", "note": ""}
def check_normality_and_homogeneity(groups: dict[str, Sequence[Any]] | Sequence[Any]) -> dict[str, Any]:
    """Combined normality + Brown-Forsythe homogeneity check for 1 or >=2 groups."""
    if isinstance(groups, dict):
        items = [(str(k), v) for k, v in groups.items()]
    elif isinstance(groups, Sequence) and groups and isinstance(groups[0], (list, tuple)):
        items = [(f"G{i}", g) for i, g in enumerate(groups)]
    else:
        n1 = check_normality(groups if isinstance(groups, Sequence) else [])
        return {"normality": n1, "homogeneity": None, "all_normal": n1["passed"] is True, "homogeneous": None, "recommended_family": "parametric" if n1["passed"] is True else "nonparametric"}
    norms, homo = {k: check_normality(v) for k, v in items}, (check_homogeneity([v for _, v in items]) if len(items) >= 2 else None)
    all_norm, is_homo = bool(norms) and all(n["passed"] is True for n in norms.values()), (homo["passed"] if homo else None)
    return {"normality": norms, "homogeneity": homo, "all_normal": all_norm, "homogeneous": is_homo, "recommended_family": "parametric" if (all_norm and (is_homo is True or is_homo is None)) else ("welch" if all_norm else "nonparametric")}
def _hl_ci(x1: Sequence[float], x2: Sequence[float], seed: int) -> tuple[float, float, float]:
    n1, n2 = len(x1), len(x2)
    if n1 <= 200 and n2 <= 200:
        diffs = sorted(a - b for a in x1 for b in x2)
        est, m, se = _quantile(diffs, 0.5), len(diffs), math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12.0)
        return est, min(est, diffs[max(0, min(m - 1, int(0.5 * m - 1.959964 * se)))]), max(est, diffs[max(0, min(m - 1, int(math.ceil(0.5 * m + 1.959964 * se)) - 1))])
    rng = random.Random(seed)
    est = _quantile(sorted(x1), 0.5) - _quantile(sorted(x2), 0.5)
    boots = sorted(_quantile(sorted(rng.choices(x1, k=n1)), 0.5) - _quantile(sorted(rng.choices(x2, k=n2)), 0.5) for _ in range(1000))
    return est, min(est, _quantile(boots, 0.025)), max(est, _quantile(boots, 0.975))
def _mwu(x1: Sequence[float], x2: Sequence[float], seed: int) -> dict[str, Any]:
    n1, n2 = len(x1), len(x2)
    ranks, tie_sum = _ranks_with_ties(list(x1) + list(x2))
    u1, n = math.fsum(ranks[:n1]) - n1 * (n1 + 1) / 2.0, n1 + n2
    sd_u = math.sqrt(max(0.0, (n1 * n2 / 12.0) * ((n + 1.0) - tie_sum / (n * (n - 1)))))
    du, (est, lo, hi) = abs(u1 - 0.5 * n1 * n2), _hl_ci(x1, x2, seed)
    return {"method": "mann_whitney_u", "statistic": u1, "df": None, "p_value": 1.0 if sd_u == 0.0 else _norm_p_two((du - 0.5) / sd_u if du > 0.5 else 0.0), "estimate": est, "estimate_metric": "hodges_lehmann_shift" if max(n1, n2) <= 200 else "difference_of_medians", "effect_size": max(-1.0, min(1.0, 2.0 * u1 / (n1 * n2) - 1.0)), "effect_metric": "rank_biserial_r", "ci_low": lo, "ci_high": hi, "ci_level": 0.95}
def _wilcoxon(diffs: Sequence[float], seed: int) -> dict[str, Any]:
    nz = [d for d in diffs if d != 0.0]
    if not (m := len(nz)):
        return {"method": "wilcoxon_signed_rank", "statistic": 0.0, "df": None, "p_value": 1.0, "estimate": 0.0, "estimate_metric": "hodges_lehmann_pseudomedian", "effect_size": 0.0, "effect_metric": "rank_biserial_r", "ci_low": 0.0, "ci_high": 0.0, "ci_level": 0.95}
    ranks, tie_sum = _ranks_with_ties([abs(d) for d in nz])
    w_pos, w_tot = math.fsum(r for d, r in zip(nz, ranks) if d > 0.0), m * (m + 1) / 2.0
    sd_w, dw = math.sqrt(max(0.0, (m * (m + 1) * (2 * m + 1) - 0.5 * tie_sum) / 24.0)), abs(w_pos - 0.5 * w_tot)
    p = 1.0 if sd_w == 0.0 else _norm_p_two((dw - 0.5) / sd_w if dw > 0.5 else 0.0)
    if len(diffs) <= 1000:
        walsh = sorted(0.5 * (diffs[i] + diffs[j]) for i in range(len(diffs)) for j in range(i, len(diffs)))
        est, se = _quantile(walsh, 0.5), math.sqrt(len(walsh) * (2 * len(diffs) + 1) / 12.0)
        lo, hi = min(est, walsh[max(0, min(len(walsh) - 1, int(0.5 * len(walsh) - 1.959964 * se)))]), max(est, walsh[max(0, min(len(walsh) - 1, int(math.ceil(0.5 * len(walsh) + 1.959964 * se)) - 1))])
    else:
        rng = random.Random(seed)
        boots = sorted(_quantile(sorted(rng.choices(diffs, k=len(diffs))), 0.5) for _ in range(1000))
        est = _quantile(sorted(diffs), 0.5)
        lo, hi = min(est, _quantile(boots, 0.025)), max(est, _quantile(boots, 0.975))
    return {"method": "wilcoxon_signed_rank", "statistic": min(w_pos, w_tot - w_pos), "df": None, "p_value": p, "estimate": est, "estimate_metric": "hodges_lehmann_pseudomedian" if len(diffs) <= 1000 else "median_difference", "effect_size": max(-1.0, min(1.0, (2.0 * w_pos - w_tot) / w_tot)), "effect_metric": "rank_biserial_r", "ci_low": lo, "ci_high": hi, "ci_level": 0.95}
def compare_two_groups(g1: Sequence[Any], g2: Sequence[Any], paired: bool = False, seed: int = 42) -> dict[str, Any]:
    """Automatic assumption-aware two-group comparison with effect size and 95% CI."""
    if paired:
        if len(g1) != len(g2):
            return _none_test("unequal paired lengths", assumption_checks={})
        diffs = [float(a) - float(b) for a, b in zip(g1, g2) if _sf(a) is not None and _sf(b) is not None]
        if len(diffs) < 3:
            return _none_test("n < 3: paired test skipped", assumption_checks={})
        norm, (md, sd_d) = check_normality(diffs), _mean_sd(diffs)
        if sd_d > 0.0 and norm["passed"] is True:
            df, se = len(diffs) - 1, sd_d / math.sqrt(len(diffs))
            t_s, tc = md / se, _t_crit(df, 0.95)
            return {"method": "paired_t", "statistic": t_s, "df": df, "p_value": _t_p_two(abs(t_s), df), "estimate": md, "estimate_metric": "mean_diff", "effect_size": md / sd_d, "effect_metric": "cohens_dz", "ci_low": md - tc * se, "ci_high": md + tc * se, "ci_level": 0.95, "assumption_checks": {"diff_normality": norm}, "engine": "stdlib"}
        return {**_wilcoxon(diffs, seed), "assumption_checks": {"diff_normality": norm}, "engine": "stdlib"}
    x1, x2 = _clean(g1), _clean(g2)
    if len(x1) < 3 or len(x2) < 3:
        return _none_test("group n < 3: test skipped", assumption_checks={})
    n1, n2, homo = check_normality(x1), check_normality(x2), check_homogeneity([x1, x2])
    (m1, s1), (m2, s2) = _mean_sd(x1), _mean_sd(x2)
    if (s1 > 0.0 or s2 > 0.0) and n1["passed"] is True and n2["passed"] is True:
        k1, k2 = len(x1), len(x2)
        j_c, md, v1, v2 = 1.0 - 3.0 / (4.0 * (k1 + k2) - 9.0), m1 - m2, s1 * s1 / k1, s2 * s2 / k2
        if homo["passed"] is True:
            df = float(k1 + k2 - 2)
            sp = math.sqrt(((k1 - 1) * s1 * s1 + (k2 - 1) * s2 * s2) / df)
            se, gv, meth = sp * math.sqrt(1.0 / k1 + 1.0 / k2), (md / sp) * j_c, "student_t"
        else:
            se, df = math.sqrt(v1 + v2), ((v1 + v2) ** 2) / (v1 * v1 / (k1 - 1) + v2 * v2 / (k2 - 1))
            gv, meth = (md / math.sqrt(0.5 * (s1 * s1 + s2 * s2))) * j_c, "welch_t"
        t_s, tc = md / se, _t_crit(df, 0.95)
        return {"method": meth, "statistic": t_s, "df": df, "p_value": _t_p_two(abs(t_s), df), "estimate": md, "estimate_metric": "mean_diff", "effect_size": gv, "effect_metric": "hedges_g", "ci_low": md - tc * se, "ci_high": md + tc * se, "ci_level": 0.95, "assumption_checks": {"normality_g1": n1, "normality_g2": n2, "homogeneity": homo}, "engine": "stdlib"}
    return {**_mwu(x1, x2, seed), "assumption_checks": {"normality_g1": n1, "normality_g2": n2, "homogeneity": homo}, "engine": "stdlib"}
def adjust_pvalues(p_values: Sequence[float], method: str = "bh") -> list[float]:
    """Adjust one family. Never silently substitute another correction."""
    method, ps = method.lower(), list(map(float, p_values))
    if method not in {"holm", "bh", "fdr_bh", "bonferroni"} or any(not 0 <= p <= 1 for p in ps):
        raise ValueError("expected finite probabilities and holm, bh, fdr_bh or bonferroni")
    m = len(ps)
    if method == "bonferroni":
        return [min(1.0, m*p) for p in ps]
    order, adj = sorted(range(m), key=lambda i: ps[i]), [0.0] * m
    if method == "holm":
        prev = 0.0
        for r, idx in enumerate(order):
            adj[idx] = max(ps[idx], prev := max(prev, min(1.0, (m - r) * ps[idx])))
        return adj
    nxt = max(ps, default=1.0)
    for r in range(m - 1, -1, -1):
        adj[order[r]] = max(ps[order[r]], nxt := min(nxt, min(1.0, ps[order[r]] * m / (r + 1))))
    return adj
def _kw_stat(gs: Sequence[Sequence[float]]) -> tuple[float, int, float, float]:
    n_tot = sum(len(g) for g in gs)
    ranks, tie_sum = _ranks_with_ties([x for g in gs for x in g])
    pos, h_raw = 0, 0.0
    for g in gs:
        h_raw += (math.fsum(ranks[pos:pos + len(g)]) ** 2) / len(g); pos += len(g)
    h_raw = (12.0 / (n_tot * (n_tot + 1.0))) * h_raw - 3.0 * (n_tot + 1.0)
    denom = 1.0 - tie_sum / (n_tot ** 3 - n_tot) if n_tot > 1 else 1.0
    h, df = max(0.0, h_raw / denom if denom > 1e-12 else 0.0), len(gs) - 1
    return h, df, _chi2_p(h, df), min(1.0, h / (n_tot - 1))  # rank epsilon squared
def _sums_of_squares(groups, grand):
    means = [math.fsum(g) / len(g) for g in groups]
    return math.fsum(len(g) * (m - grand) ** 2 for g, m in zip(groups, means)), math.fsum((x - m) ** 2 for g, m in zip(groups, means) for x in g)
def _om2(sub: Sequence[Sequence[float]]) -> tuple[float, float, float, float]:
    nt, gm = sum(len(g) for g in sub), math.fsum(x for g in sub for x in g) / sum(len(g) for g in sub)
    ssb, ssw = _sums_of_squares(sub, gm)
    msw = ssw / max(1, nt - len(sub))
    total = ssb + ssw + msw
    return ((ssb / (len(sub) - 1)) / msw if msw else 0.0), float(len(sub) - 1), float(nt - len(sub)), max(0.0, (ssb - (len(sub) - 1) * msw) / total) if total else 0.0
def compare_multi_groups(groups: dict[str, Sequence[Any]] | Sequence[Sequence[Any]], posthoc_correction: str | None = None, seed: int = 42) -> dict[str, Any]:
    """Route One-way ANOVA / Welch ANOVA / Kruskal-Wallis with post-hoc & 95% CI."""
    cmap = [(str(k), _clean(v)) for k, v in (groups.items() if isinstance(groups, dict) else [(f"G{i}", g) for i, g in enumerate(groups)])]
    if len(cmap) < 2 or any(len(v) < 2 for _, v in cmap):
        return _none_test("requires >= 2 groups with n >= 2", df1=None, df2=None, pairwise_results=[], assumption_checks={})
    automatic = posthoc_correction is None
    posthoc_correction = "holm" if automatic else posthoc_correction.lower()
    adjust_pvalues([], posthoc_correction)
    # A common binary rescaling preserves ranks and all dimensionless statistics.
    shift = -math.frexp(max(abs(x) for _, g in cmap for x in g))[1]
    cmap = [(key, [math.ldexp(x, shift) for x in g]) for key, g in cmap]
    gs, names = [v for _, v in cmap], [nm for nm, _ in cmap]
    if min(map(min, gs)) == max(map(max, gs)):
        return _none_test("all values tied", df1=None, df2=None, pairwise_results=[], assumption_checks={})
    norms, homo = {k: check_normality(v) for k, v in cmap}, check_homogeneity(gs)
    summaries = [_mean_sd(g) for g in gs]
    all_norm, any_var = all(n["passed"] is True for n in norms.values()), any(sd > 0.0 for _, sd in summaries)
    rng, n_tot, k, has_q = random.Random(seed), sum(len(v) for v in gs), len(gs), HAS_SCIPY and hasattr(sp_stats, "studentized_range")
    pairs, pw = [(i, j) for i in range(k) for j in range(i + 1, k)], []
    if all_norm and any_var:
        f_stat, df1, df2, eff = _om2(gs)
        is_homo = homo["passed"] is True
        if not is_homo:
            ws = [len(g) / sd ** 2 for g, (_, sd) in zip(gs, summaries)]
            w_sum = math.fsum(ws)
            m_w = math.fsum(w * mean for w, (mean, _) in zip(ws, summaries)) / w_sum
            lam = math.fsum(((1.0 - w / w_sum) ** 2) / (len(g) - 1) for w, g in zip(ws, gs))
            f_stat, df2 = (math.fsum(w * (mean - m_w) ** 2 for w, (mean, _) in zip(ws, summaries)) / (k - 1)) / (1.0 + 2.0 * (k - 2) * lam / (k * k - 1)), max(1.0, (k * k - 1) / max(1e-12, 3.0 * lam))
        pv, meth, eff_m = _f_p(f_stat, df1, df2), "oneway_anova" if is_homo else "welch_anova", "omega_squared"
        boots = sorted(_om2([[rng.choice(g) for _ in range(len(g))] for g in gs])[3] for _ in range(300))
        sp_w = math.sqrt(math.fsum((len(g) - 1) * sd ** 2 for g, (_, sd) in zip(gs, summaries)) / (n_tot - k))
        has_q = has_q and automatic
        q_name, fb_name, raw_ps = ("tukey_hsd", "pooled_pairwise_t_", []) if is_homo else ("games_howell", "welch_pairwise_t_", [])
        fb_name += posthoc_correction
        for i, j in pairs:
            (m1, s1), (m2, s2) = summaries[i], summaries[j]
            v1, v2 = s1 * s1 / len(gs[i]), s2 * s2 / len(gs[j])
            if is_homo:
                t_v, df_ij = (m1-m2) / (sp_w * math.sqrt(1/len(gs[i]) + 1/len(gs[j]))), df2
            else:
                t_v = (m1-m2) / math.sqrt(v1+v2)
                df_ij = 1 / ((v1/(v1+v2))**2/(len(gs[i])-1) + (v2/(v1+v2))**2/(len(gs[j])-1))
            raw_ps.append(pr := _t_p_two(abs(t_v), df_ij))
            pw.append({"comparison": f"{names[i]} vs {names[j]}", "method": q_name if has_q else fb_name, "statistic": t_v, "df": df_ij, "p_value": pr, **({"p_adj": _clamp_p(float(sp_stats.studentized_range.sf(abs(t_v) * math.sqrt(2.0), k, df_ij))), "correction_method": q_name} if has_q else {"fallback_note": f"used {fb_name}"})})
        if not has_q:
            for row, pa in zip(pw, adjust_pvalues(raw_ps, posthoc_correction)):
                row["p_adj"], row["correction_method"] = pa, posthoc_correction
    else:
        f_stat, df_kw, pv, eff = _kw_stat(gs)
        df1, df2, meth, eff_m = float(df_kw), None, "kruskal_wallis", "epsilon_squared"
        boots = sorted(_kw_stat([[rng.choice(g) for _ in range(len(g))] for g in gs])[3] for _ in range(300))
        ranks, tie_sum = _ranks_with_ties([x for g in gs for x in g])
        offs = [sum(len(g) for g in gs[:idx]) for idx in range(k + 1)]
        r_means = [math.fsum(ranks[offs[idx]:offs[idx + 1]]) / len(gs[idx]) for idx in range(k)]
        c_tie = (n_tot * (n_tot + 1.0) / 12.0) - tie_sum / (12.0 * max(1, n_tot - 1))
        zs = [(r_means[i] - r_means[j]) / math.sqrt(max(1e-30, c_tie * (1.0 / len(gs[i]) + 1.0 / len(gs[j])))) for i, j in pairs]
        raw_ps = [_norm_p_two(abs(z)) for z in zs]
        pw = [{"comparison": f"{names[i]} vs {names[j]}", "method": f"dunn_{posthoc_correction}", "statistic": z, "df": None, "p_value": pr, "p_adj": pa, "correction_method": posthoc_correction} for (i, j), z, pr, pa in zip(pairs, zs, raw_ps, adjust_pvalues(raw_ps, posthoc_correction))]
    return {"method": meth, "statistic": f_stat, "df1": df1, "df2": df2, "p_value": pv, "estimate": eff, "effect_size": eff, "effect_metric": eff_m, "ci_low": min(eff, _quantile(boots, 0.025)), "ci_high": max(eff, _quantile(boots, 0.975)), "ci_level": 0.95, "pairwise_results": pw, "assumption_checks": {"normality": norms, "homogeneity": homo}, "engine": "scipy+stdlib" if has_q else "stdlib"}
def correlation_test(xs: Sequence[Any], ys: Sequence[Any], method: str = "auto") -> dict[str, Any]:
    """Pearson r or Spearman rho with r^2 and Fisher-z 95% CI."""
    if len(xs) != len(ys):
        return _none_test("unequal paired lengths", r=None, r_squared=None)
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys) if _sf(x) is not None and _sf(y) is not None]
    if (n := len(pairs)) < 3 or max(p[0] for p in pairs) == min(p[0] for p in pairs) or max(p[1] for p in pairs) == min(p[1] for p in pairs):
        return _none_test("n < 3 or zero variance: correlation skipped", r=None, r_squared=None)
    px, py = [p[0] for p in pairs], [p[1] for p in pairs]
    use_m = ("pearson" if (check_normality(px)["passed"] is True and check_normality(py)["passed"] is True) else "spearman") if method == "auto" else method.lower()
    ux, uy = (_ranks_with_ties(px)[0], _ranks_with_ties(py)[0]) if use_m == "spearman" else (px, py)
    mx, my = math.fsum(ux) / n, math.fsum(uy) / n
    dx, dy = [a - mx for a in ux], [b - my for b in uy]
    sx, sy = max(abs(a) for a in dx), max(abs(b) for b in dy)
    if sx <= 0.0 or sy <= 0.0:
        return _none_test("zero rank/value variance", r=None, r_squared=None)
    den = math.sqrt(math.fsum((a / sx) ** 2 for a in dx) * math.fsum((b / sy) ** 2 for b in dy))
    r, df = max(-1.0, min(1.0, math.fsum((a / sx) * (b / sy) for a, b in zip(dx, dy)) / den)), n - 2
    pv = 0.0 if abs(r) >= 1.0 - 1e-12 else _t_p_two(abs(r * math.sqrt(df / max(1e-15, 1.0 - r * r))), df)
    rc, se = max(-1.0 + 1e-12, min(1.0 - 1e-12, r)), 1.0 / math.sqrt(max(1, n - 3))
    lo, hi = (-1.0, 1.0) if n <= 3 else (min(r, math.tanh(math.atanh(rc) - 1.959964 * se)), max(r, math.tanh(math.atanh(rc) + 1.959964 * se)))
    return {"method": use_m, "r": r, "estimate": r, "effect_size": r, "r_squared": r * r, "df": df, "p_value": pv, "ci_low": lo, "ci_high": hi, "ci_level": 0.95, "engine": "stdlib"}
def _solve_ls(A: list[list[float]], b: list[float]) -> tuple[list[float], tuple[list[list[float]], list[float]] | None, int]:
    m, p = len(A), len(A[0])
    sc = [(cm * math.sqrt(math.fsum((A[i][j] / cm) ** 2 for i in range(m))) if (cm := max(abs(A[i][j]) for i in range(m))) > 0.0 else 0.0) for j in range(p)]
    if any(s <= 0.0 or not math.isfinite(s) for s in sc):
        return [0.0] * p, None, 0
    bs = max((abs(v) for v in b), default=0.0)
    bn, an = ([v / bs for v in b] if bs > 0.0 else [0.0] * m), [[A[i][j] / sc[j] for j in range(p)] for i in range(m)]
    xtx = [[math.fsum(an[i][j] * an[i][k] for i in range(m)) for k in range(p)] for j in range(p)]
    aug = [xtx[j][:] + [1.0 if j == k else 0.0 for k in range(p)] + [math.fsum(an[i][j] * bn[i] for i in range(m))] for j in range(p)]
    rank = 0
    for col in range(p):
        piv = max(range(col, p), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) <= 1e-12 * max(1.0, max(abs(aug[r][col]) for r in range(col, p))):
            continue
        aug[col], aug[piv] = aug[piv], aug[col]
        aug[col] = [v / aug[col][col] for v in aug[col]]
        for r in range(p):
            if r != col and aug[r][col] != 0.0:
                aug[r] = [aug[r][k] - aug[r][col] * aug[col][k] for k in range(2 * p + 1)]
        rank += 1
    if rank < p:
        return [0.0] * p, None, rank
    beta, inv_norm = [(aug[j][2 * p] * bs) / sc[j] for j in range(p)], [[aug[j][p + k] for k in range(p)] for j in range(p)]
    return ([0.0] * p, None, rank - 1) if not (all(math.isfinite(v) for v in beta) and all(math.isfinite(v) for r in inv_norm for v in r)) else (beta, (inv_norm, sc), rank)
def _vif_item(xv: list[list[float]], j: int, p: int, n: int, name: str) -> dict[str, Any]:
    xj = [r[j] for r in xv]
    if max(xj) == min(xj) or p == 1:
        return {"feature": name, "vif": None if max(xj) == min(xj) else 1.0, "collinear": max(xj) == min(xj)}
    x_oth = [[1.0] + [r[k] for k in range(p) if k != j] for r in xv]
    bj, invj, rj_rank = _solve_ls(x_oth, xj)
    mx = math.fsum(xj) / n
    if invj is None or rj_rank < p or (sc := max(abs(v - mx) for v in xj)) <= 0.0:
        return {"feature": name, "vif": None, "collinear": True}
    r2_j = 1.0 - math.fsum(((xj[i] - math.fsum(x_oth[i][k] * bj[k] for k in range(p))) / sc) ** 2 for i in range(n)) / math.fsum(((v - mx) / sc) ** 2 for v in xj)
    return {"feature": name, "vif": None, "collinear": True} if r2_j >= 1.0 - 1e-12 else {"feature": name, "vif": 1.0 / (1.0 - r2_j), "collinear": False}
def ols_with_vif(X: Sequence[Sequence[Any]], y: Sequence[Any], feature_names: Sequence[str] | None = None) -> dict[str, Any]:
    """Multiple OLS regression with extreme-scale protection, VIF guard, and singular fallback."""
    rows = [([float(v) for v in xr], float(yv)) for xr, yv in zip(X, y) if _sf(yv) is not None and all(_sf(v) is not None for v in xr)]
    n, p = len(rows), len(rows[0][0]) if rows else 0
    names = list(feature_names) if feature_names else [f"x{j}" for j in range(p)]
    empty = {"r2": None, "adj_r2": None, "f_stat": None, "df1": p, "df2": max(0, n - p - 1), "p_value": None, "coefficients": [], "vif": [], "residual_normality": None, "degraded": True, "engine": "stdlib"}
    if len(X) != len(y) or len(names) != p or any(len(r) != p for r, _ in rows):
        return {**empty, "note": "inconsistent regression input lengths"}
    if n <= p + 1 or p == 0:
        return {**empty, "note": "insufficient observations (n <= p + 1)"}
    xv, yv = [r[0] for r in rows], [r[1] for r in rows]
    ym = math.fsum(yv) / n
    if (ysc := max((abs(v - ym) for v in yv), default=0.0)) <= 0.0:
        return {**empty, "note": "zero variance in target y"}
    beta, inv_pack, rank = _solve_ls((design := [[1.0] + r for r in xv]), yv)
    vifs = [_vif_item(xv, j, p, n, names[j]) for j in range(p)]
    if inv_pack is None or rank < p + 1:
        return {**empty, "vif": vifs, "note": "rank-deficient or collinear design matrix"}
    inv_norm, col_sc = inv_pack
    resids = [yv[i] - math.fsum(design[i][k] * beta[k] for k in range(p + 1)) for i in range(n)]
    ss_tot_n, ss_res_n = math.fsum(((v - ym) / ysc) ** 2 for v in yv), math.fsum((r / ysc) ** 2 for r in resids)
    r2, df1, df2 = max(0.0, min(1.0, 1.0 - ss_res_n / ss_tot_n)), p, n - p - 1
    s_norm, tc = math.sqrt(max(0.0, ss_res_n / df2)), _t_crit(df2, 0.95)
    coefs = [{"term": cn, "beta": beta[ki], "se": (se := (ysc * s_norm * math.sqrt(max(0.0, inv_norm[ki][ki]))) / col_sc[ki]), "t_stat": (tv := beta[ki] / se if se > 0.0 else None), "p_value": _t_p_two(abs(tv), df2) if tv is not None else None, "ci_low": beta[ki] - tc * se, "ci_high": beta[ki] + tc * se} for ki, cn in enumerate(["intercept"] + names)]
    f_stat = ((ss_tot_n - ss_res_n) / df1) / (ss_res_n / df2) if ss_res_n > 0.0 else None
    return {"r2": r2, "adj_r2": 1.0 - (1.0 - r2) * (n - 1) / df2, "f_stat": f_stat, "df1": df1, "df2": df2, "p_value": _f_p(f_stat, df1, df2) if f_stat is not None else None, "coefficients": coefs, "vif": vifs, "residual_normality": check_normality(resids), "degraded": False, "engine": "stdlib"}
describe_numeric, two_group_test, multigroup_test, ols_regression = describe_series, compare_two_groups, compare_multi_groups, ols_with_vif
