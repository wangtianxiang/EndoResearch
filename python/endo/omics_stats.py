"""Compare independent groups of normalized abundances.

Run python -I analyze.py beside analysis-input.json in an export directory.
Use Python 3.12, NumPy 2.3.5 and SciPy 1.16.3. Keep each independent sample
in its own column. Raw counts, paired designs and batch adjustment require
separate methods. All reported effects use case relative to control.
"""
import json
import math
from pathlib import Path
from statistics import fmean, variance

import numpy as np
import scipy
from scipy import stats
from scipy.special import stdtr, stdtrit


def _number(value):
    return type(value) in (int, float) and -1e100 <= value <= 1e100


def _validate(matrix, options):
    if not isinstance(matrix, dict) or not isinstance(options, dict):
        raise ValueError("请检查矩阵与分析选项。")
    features, samples, groups, values = (matrix.get(k) for k in ("features", "samples", "groups", "values"))
    if (not all(isinstance(v, list) for v in (features, samples, groups, values))
            or not 0 < len(features) == len(values) <= 5000
            or not 0 < len(samples) == len(groups) <= 256
            or len(features) * len(samples) > 100000
            or any(not isinstance(r, list) or len(r) != len(samples) for r in values)):
        raise ValueError("请检查矩阵维度。最多 5000 个特征、256 个样本、100000 个观测值。")
    if (not all(isinstance(s, str) and s.strip() == s and s for s in features + samples + groups)
            or len(set(features)) != len(features) or len(set(samples)) != len(samples)):
        raise ValueError("特征和样本编号需各自唯一。请检查空白名称及分组。")
    if (options.get("kind") not in ("expression", "metabolite")
            or options.get("scale") not in ("linear", "log2")
            or not _number(options.get("fold")) or options["fold"] < 1
            or not _number(options.get("fdr")) or not 0 < options["fdr"] <= 1):
        raise ValueError("请确认已归一化的数据类型、尺度、倍数阈值 ≥ 1 和 0 < FDR ≤ 1。")
    roles = [options.get(key, "") for key in ("control", "case", "qc", "blank")]
    if not all(isinstance(role, str) for role in roles):
        raise ValueError("请使用分组名称指定各组。")
    selected = [role for role in roles if role]
    if (len(selected) != len(set(selected)) or not set(selected) <= set(groups)
            or min(groups.count(role) for role in roles[:2]) < 2):
        raise ValueError("各组名称必须存在且互不相同。对照组和实验组各需至少两个独立样本。")
    for row in values:
        for value in row:
            if value is None:
                continue
            if not _number(value) or (value and abs(value) < 1e-100):
                raise ValueError("数值必须有限，非零绝对值应在 1e-100 至 1e100 之间。")
            if options["scale"] == "linear" and value < 0:
                raise ValueError("线性丰度不能为负，请核对输入尺度。")
            if options["scale"] == "log2" and abs(value) > 500:
                raise ValueError("请核对 log2 输入尺度，数值应在 −500 至 500 之间。")


def _compare(row, control, case, log_scale):
    a, b = len(control), len(case)
    row.update(n_control=a, n_case=b, mean_control=fmean(control) if a else None,
               mean_case=fmean(case) if b else None, difference=None, low=None, high=None,
               fc=None, log2fc=None, p=None, fdr=None, significant=False)
    if not a or not b:
        row["flags"].append("至少一组无有效观测")
        return
    x, y = row["mean_control"], row["mean_case"]
    delta = row["difference"] = y - x
    if log_scale:
        row.update(fc=2.0 ** delta, log2fc=delta)
    elif x == 0:
        row["flags"].append("对照均值为零，FC 未定义")
    else:
        row["fc"] = y / x
        if y == 0:
            row["flags"].append("实验均值为零，log₂FC 未定义")
        else:
            row["log2fc"] = math.log2(row["fc"])
    if min(a, b) < 2:
        row["flags"].append("有效样本不足，未检验")
        return
    u, v = variance(control) / a, variance(case) / b
    if u + v == 0:
        row["flags"].append("两组组内方差均为零，未检验")
        return
    # Scale the variance terms first to avoid squaring extreme magnitudes.
    se = math.sqrt(u + v)
    df = 1 / ((u / (u + v)) ** 2 / (a - 1) + (v / (u + v)) ** 2 / (b - 1))
    p = float(2 * stdtr(df, -abs(delta) / se))
    radius = float(stdtrit(df, .975)) * se
    if not math.isfinite(p) or not math.isfinite(radius):
        row["flags"].append("数值超出检验精度，未检验")
        return
    row.update(p=p, low=delta - radius, high=delta + radius)


def _ordination(matrix, blank, warnings):
    # Exclude blanks only. Keep all other samples, even if they limit complete coverage.
    keep = [i for i, group in enumerate(matrix["groups"]) if group != blank]
    names = [matrix["samples"][i] for i in keep]
    data = np.asarray(matrix["values"], dtype=float)[:, keep]
    complete = np.isfinite(data).all(axis=1)
    selected = np.flatnonzero(complete & (np.ptp(data, axis=1) > 0))
    if len(selected) != len(data):
        warnings.append(f"PCA 和热图不使用 {len(data) - int(complete.sum())} 个含缺失特征、"
                        f"{int(complete.sum()) - len(selected)} 个常量特征。")
    # Remove any large constant offset before centering nearly equal values.
    x = data[selected]
    x -= x[:, :1].copy()
    x -= x.mean(axis=1, keepdims=True)
    sd = x.std(axis=1, ddof=1)
    z = x / sd[:, None]
    top = np.argsort(-sd, kind="stable")[:30]
    heatmap = dict(features=[matrix["features"][selected[i]] for i in top],
                   samples=names, values=z[top].tolist())
    pca = dict(features=len(selected), explained=[], scores=[])
    if len(selected) >= 2:
        try:
            left, singular, _ = np.linalg.svd(z.T, full_matrices=False)
        except np.linalg.LinAlgError:
            raise ValueError("PCA 分解未收敛，请核对数据尺度。") from None
        if singular[1] > singular[0] * max(z.shape) * np.finfo(float).eps:
            scores = left[:, :2] * singular[:2]
            # Fix sign ambiguity for repeatable axes.
            for column in scores.T:
                if column[np.argmax(abs(column))] < 0:
                    column *= -1
            pca["explained"] = (singular[:2] ** 2 / (singular ** 2).sum()).tolist()
            pca["scores"] = [dict(sample=names[j], group=matrix["groups"][i],
                                  pc1=float(scores[j, 0]), pc2=float(scores[j, 1]))
                             for j, i in enumerate(keep)]
    if not pca["scores"]:
        warnings.append("完整可变特征不足或矩阵秩小于 2，未生成二维 PCA。")
    return pca, heatmap


def analyze(matrix, options):
    """Preserve all features, including those with undefined effects or tests."""
    _validate(matrix, options)
    log_scale = options["scale"] == "log2"
    groups = matrix["groups"]
    samples = [dict(sample=name, group=groups[i], missing=sum(r[i] is None for r in matrix["values"]))
               for i, name in enumerate(matrix["samples"])]
    indices = {key: [i for i, g in enumerate(groups) if g == options.get(key)]
               for key in ("control", "case", "qc", "blank")}
    warnings = []
    if any(s["missing"] for s in samples):
        warnings.append("含缺失值。逐特征使用各组有效观测，未填补缺失，请核对有效样本数。")
    if sum(map(len, indices.values())) < len(groups):
        warnings.append("未指定角色的组仅用于缺失汇总、PCA 和热图，不参与差异检验。")
    rows = []
    for feature, values in zip(matrix["features"], matrix["values"]):
        def observed(key):
            return [values[i] for i in indices[key] if values[i] is not None]

        def linear(key):
            return [2.0 ** v if log_scale else v for v in observed(key)]

        qc, blank = linear("qc"), linear("blank")
        row = dict(feature=feature, missing=values.count(None), n_qc=len(qc), n_blank=len(blank),
                   qc_cv=None, blank_mean=fmean(blank) if blank else None, flags=[])
        if indices["qc"]:
            if len(qc) < 2 or fmean(qc) == 0:
                row["flags"].append("QC 数量不足或均值为零，CV 未定义")
            else:
                row["qc_cv"] = 100 * math.sqrt(variance(qc)) / fmean(qc)
        if indices["blank"] and not blank:
            row["flags"].append("空白组无有效观测")
        _compare(row, observed("control"), observed("case"), log_scale)
        rows.append(row)
    tested = [r for r in rows if r["p"] is not None]
    if tested:
        adjusted = stats.false_discovery_control([r["p"] for r in tested], method="bh")
        threshold = math.log2(options["fold"])
        for row, q in zip(tested, adjusted):
            row["fdr"] = float(q)
            row["significant"] = (row["log2fc"] is not None and row["fdr"] <= options["fdr"]
                                  and abs(row["log2fc"]) >= threshold)
    if len(tested) != len(rows):
        warnings.append(f"共 {len(rows)} 个特征，{len(tested)} 个有有效 p 值并参与 BH 校正。请查看提示。")
    pca, heatmap = _ordination(matrix, options.get("blank"), warnings)
    method = dict(test="Two-sided independent Welch t", scale=options["scale"],
                  contrast="case - control (95% CI)", correction="Benjamini-Hochberg",
                  fc="2^(mean log2 case - mean log2 control)" if log_scale else "mean case / mean control",
                  qc="Linear sample CV (%) and arithmetic blank mean", missing="Available observations",
                  pca="Nonblank samples, complete variable features, z-score (ddof=1), SVD",
                  heatmap="As PCA, top 30 by input SD", numpy=np.__version__, scipy=scipy.__version__)
    return dict(rows=rows, samples=samples, pca=pca, heatmap=heatmap, warnings=warnings,
                tested=len(tested), method=method)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    source = json.loads((root / "analysis-input.json").read_text(encoding="utf-8"))
    report = analyze(source["matrix"], source["options"])
    output = json.dumps(report, allow_nan=False, ensure_ascii=False, indent=2)
    with (root / "analysis-recomputed.json").open("x", encoding="utf-8") as target:
        target.write(output)
