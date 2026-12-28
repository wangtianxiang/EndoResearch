"""Offline drafting from explicitly selected project-local evidence. No writes or model calls."""
import base64
import hashlib
import json
import math

from . import analysis, audit, figures, omics


def catalog(db, current):
    entries = [dict(kind="project", run_id=current["id"], label=f"实验设计 · r{current['revision']}")]
    if audit.exists(db, "expression_runs"):
        for key, rev, target in db.execute("SELECT id,revision,target FROM expression_runs ORDER BY rowid DESC"):
            entries.append(dict(kind="qpcr", run_id=key, label=f"qPCR · {target} · r{rev} · {key[:8]}"))
    if audit.exists(db, "matrix_runs"):
        for key, rev, raw in db.execute("SELECT id,revision,options FROM matrix_runs ORDER BY rowid DESC"):
            opts = json.loads(raw)
            name = "代谢组" if opts["kind"] == "metabolite" else "基因表达"
            label = f"{name} · {opts['case']} / {opts['control']} · r{rev} · {key[:8]}"
            entries.append(dict(kind="omics", run_id=key, label=label))
    return entries


def _project(current):
    design, roster = current["design"], current["roster"]
    if roster["errors"]:
        raise ValueError("请先修正实验设计中的错误。")
    encoded = json.dumps(design, sort_keys=True, separators=(",", ":")).encode()
    def span(field):
        values = {int(g.get(field) or design[field]) for g in design["groups"]}
        return min(values) if len(values) == 1 else f"{min(values)}–{max(values)}"
    metrics = dict(groups=len(design["groups"]), samples=len(roster["samples"]), repeats=span("repeats"),
                   plates=roster["plates"], wells=roster["wells"], n=span("n"))
    return dict(revision=current["revision"], sha256=hashlib.sha256(encoded).hexdigest(), metrics=metrics), design, None


def _expression(db, key, method):
    run = analysis.get(db, key)
    opts = run["options"]
    if len(run["summary"]) > 16 or len(run["points"]) > 1000:
        raise ValueError("报告中单次 qPCR 分析最多包含 16 组、1000 个样本。")
    metrics = dict(target=opts["target"], reference=opts["reference"], control=opts["control"],
                   baseline=run["baseline"], n=len(run["points"]), excluded=len(opts["exclude"]),
                   skipped=len(run["skipped"]), incomplete=len(run["incomplete"]),
                   qc_flags=sum(bool(r["flags"]) for r in run["qc"]["checks"]), method=method)
    for i, group in enumerate(run["summary"], 1):
        for k in ("group", "n", "mean", "sd", "sem"):
            if group[k] is not None:
                metrics[f"{k}_{i}"] = group[k]
    if method != "none":
        from .inference import compare
        stats = compare(run, method)
        if "error" in stats:
            metrics["method"] = "none"
        else:
            if "anova_p" in stats:
                metrics["anova_p"] = stats["anova_p"]
            for i, row in enumerate(stats["comparisons"], 1):
                metrics[f"comparison_{i}"] = row["group"]
                for k in ("effect", "low", "high", "p"):
                    metrics[f"{k}_{i}"] = row[k]
    latest = None
    if audit.exists(db, "figures"):
        latest = db.execute("SELECT id,version,spec FROM figures WHERE run_id=? ORDER BY rowid DESC LIMIT 1",
                            (key,)).fetchone()
    if latest:
        figure_id, version, spec = latest[0], latest[1], json.loads(latest[2])
    else:
        figure_id, version = "", 0
        spec = dict(kind="scatter", error="sem", title=opts["target"][:80], ylabel="Relative expression",
                    order=[r["group"] for r in run["summary"]], width=840, height=480, color="#08796f", font=11)
    figures.validate(spec, run)
    return dict(revision=run["source_revision"], sha256=run["qc"]["sha256"], metrics=metrics,
                figure_id=figure_id, version=version), run, spec


def _matrix(db, key):
    run = omics.load(db, key)
    opts, result = run["comparison"], run["result"]
    metrics = {k: opts[k] for k in ("case", "control", "scale", "fold", "fdr")}
    rows = result["rows"]
    metrics.update(features=len(rows), tested=result["tested"], significant=sum(r["significant"] for r in rows),
                   missing=sum(r["missing"] for r in rows), samples=len(result["samples"]),
                   qc_flags=sum(bool(r["flags"]) for r in rows))
    for i, fraction in enumerate(result["pca"]["explained"], 1):
        metrics[f"pc{i}"] = fraction
    ordered = sorted(rows, key=lambda r: r["fdr"] if r["fdr"] is not None else math.inf)[:10]
    for i, row in enumerate(ordered, 1):
        for k in ("feature", "fc", "log2fc", "p", "fdr", "n_case", "n_control", "qc_cv", "blank_mean",
                  "mean_control", "mean_case", "difference", "low", "high"):
            if row[k] is not None:
                metrics[f"{k}_{i}"] = row[k]
    return dict(revision=run["source_revision"], sha256=run["matrix"]["sha256"], metrics=metrics), run, ordered


def _records(db, current, selection):
    if (not isinstance(selection, dict) or set(selection) != {"language", "style", "method", "sources"}
            or selection["language"] not in ("zh", "en")
            or selection["style"] not in ("report", "paper", "meeting")
            or selection["method"] not in ("welch", "paired", "dunnett", "none")
            or not isinstance(selection["sources"], list) or not 1 <= len(selection["sources"]) <= 4):
        raise ValueError("请选择 1 至 4 项来源、语言、文档类型和检验方法。")
    seen = set()
    for index, ref in enumerate(selection["sources"], 1):
        if not isinstance(ref, dict) or set(ref) != {"kind", "run_id"} or not isinstance(ref["run_id"], str):
            raise ValueError("无效来源。")
        kind, key = ref["kind"], ref["run_id"]
        if kind not in ("project", "qpcr", "omics") or (kind, key) in seen:
            raise ValueError("来源无效或重复。")
        seen.add((kind, key))
        if kind == "project" and key == current["id"]:
            entry, run, extra = _project(current)
        elif kind == "qpcr":
            entry, run, extra = _expression(db, key, selection["method"])
        elif kind == "omics":
            entry, run, extra = _matrix(db, key)
        else:
            raise ValueError("请使用当前项目的来源。")
        for value in entry["metrics"].values():
            if isinstance(value, str):
                if "[[" in value or "]]" in value:
                    raise ValueError("来源名称含保留的双括号，请检查。")
            elif type(value) not in (float, int) or not math.isfinite(value):
                raise ValueError("来源含无效数值。")
        yield dict(ref, **entry, label=f"S{index}"), run, extra


def provenance(db, current, selection):
    """Compare these records to a draft's evidence to detect changes, including saved plot versions."""
    return [entry for entry, _, _ in _records(db, current, selection)]


def _n(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("来源含非有限数值。")
        return format(value, ".6g")
    return str(value)


class _Draft:
    def __init__(self, selection):
        self.selection = selection
        self.methods, self.results, self.summary, self.interpretation = [], [], [], []
        self.tables, self.images, self.warnings, self.sources = [], [], [], []

    def t(self, zh, en):
        return zh if self.selection["language"] == "zh" else en

    def table(self, caption, headers, rows):
        self.tables.append(dict(caption=self.tag + caption, headers=headers,
                                rows=[[_n(value) for value in row] for row in rows]))

    def project(self, m, design):
        t = self.t
        self.table(t("计划分组", "Planned groups"), [t("组别", "Group"), t("浓度", "Concentration"),
                                                    t("单位", "Unit"), t("计划样本数", "Planned n"), t("重复", "Replicates")],
                   [[g["label"], g["concentration"], g["unit"], g.get("n") or design["n"], g.get("repeats") or design["repeats"]] for g in design["groups"]])
        self.methods.append(self.tag + t(
            f"计划每组 {m['n']} 个独立样本，每个样本 {m['repeats']} 个技术重复。以下为设计记录，未核实执行情况。",
            f"The design specifies {m['n']} independent samples per group and {m['repeats']} technical "
            "replicate(s) per sample. Execution has not been verified."))
        for field, label in [("source", t("来源", "Source")), ("period", t("干预期", "Period")),
                             ("batch", t("批次", "Batch"))]:
            if design[field]:
                self.methods.append(f"{self.tag}{label} · {design[field]}")
        text = self.tag + t(f"计划 {m['groups']} 组，共 {m['samples']} 个样本，分布在 {m['plates']} 块板上。",
                            f"The plan covers {m['groups']} groups, {m['samples']} samples and {m['plates']} plates.")
        self.summary.append(text)
        self.results.append(text)

    def expression(self, entry, run, spec):
        m, t = entry["metrics"], self.t
        label = self.tag + f"qPCR · {m['target']} · "
        self.methods.append(label + t(
            f"内参 {m['reference']}，对照 {m['control']}。样本内有效复孔先取均值，再计算 ΔCt。"
            f"以对照组平均 ΔCt（{_n(m['baseline'])}）为基准计算 2^(−ΔΔCt)。",
            f"Reference {m['reference']}, control {m['control']}. Valid replicates were averaged within sample "
            f"before computing ΔCt. The control mean ΔCt ({_n(m['baseline'])}) anchored 2^(−ΔΔCt)."))
        self.methods.append(self.tag + t(
            f"质控标记 {m['qc_flags']} 项，人工排除 {m['excluded']} 条，跳过 {m['skipped']} 条缺失或未扩增读数，"
            f"不完整样本 {m['incomplete']} 个。复核记录：{run['options']['reason']}",
            f"Flagged QC checks: {m['qc_flags']}. Manual exclusions: {m['excluded']}. Missing or undetected "
            f"readings skipped: {m['skipped']}. Incomplete samples: {m['incomplete']}. "
            f"Review note: {run['options']['reason']}"))
        if any(m[k] for k in ("qc_flags", "excluded", "skipped", "incomplete")):
            self.warnings.append(self.tag + t("请核对质控记录与排除清单。", "Check QC flags and exclusions."))
        self.table(t("样本相对表达量", "Relative expression by sample group"),
                   [t("组别", "Group"), "n", t("均值", "Mean"), "SD", "SEM"],
                   [[r[k] for k in ("group", "n", "mean", "sd", "sem")] for r in run["summary"]])
        means = ", ".join(f"{r['group']} = {_n(r['mean'])} (n={r['n']})" for r in run["summary"])
        self.results.append(label + t("相对量均值 ", "Mean relative expression ") + means)
        method = m["method"]
        if method == "none":
            self.summary.append(label + t(f"共 {m['n']} 个有效样本，仅作描述。", f"{m['n']} valid samples, descriptive only."))
            if self.selection["method"] != "none":
                self.warnings.append(self.tag + t("所选检验不适用，仅报告描述统计。请核对样本数、配对、批次和方差。",
                                                  "Requested test unavailable. Check sample counts, pairing, batches "
                                                  "and variance. Only descriptive statistics are shown."))
        else:
            name = {"welch": "Welch t", "paired": t("配对 t", "paired t"), "dunnett": "ANOVA + Dunnett"}[method]
            self.methods.append(self.tag + t(f"在 ΔCt 尺度进行双侧 {name} 检验，按各组减对照报告差值。",
                                             f"Two-sided {name} comparisons on ΔCt, each group minus control."))
            if "anova_p" in m:
                self.results.append(self.tag + f"ANOVA p={_n(m['anova_p'])}")
            contrasts = []
            for i in range(1, len(run["summary"])):
                contrasts.append([m[f"{key}_{i}"] for key in ("comparison", "effect", "low", "high", "p")])
            self.table(t("ΔCt 差值与 95% 置信区间", "ΔCt differences with 95% confidence intervals"),
                       [t("组别", "Group"), "ΔCt", t("下限", "Lower"), t("上限", "Upper"),
                        "Dunnett p" if method == "dunnett" else "p"], contrasts)
            group, effect, low, high, p = map(_n, contrasts[0])
            text = label + f"{group} − {m['control']}, ΔCt = {effect}, 95% CI [{low}, {high}], {name} p={p}."
            self.summary.append(text)
            self.results.append(text)
            includes_zero = sum(row[2] <= 0 <= row[3] for row in contrasts)
            self.interpretation.append(label + t(
                f"{len(contrasts)} 个比较中，{includes_zero} 个 ΔCt 差值的 95% 区间包含零。"
                "区间包含零不能证明等效。ΔCt 差值为负表示该组相对表达量的几何均值较高。",
                f"Of {len(contrasts)} comparisons, {includes_zero} had 95% intervals for ΔCt differences "
                "that included zero. Inclusion does not establish equivalence. A negative ΔCt difference "
                "corresponds to higher geometric mean relative expression."))
        raw, _ = figures.render(run, spec, ["png"])
        origin = t("自动图", "Generated plot") if not entry["version"] else f"{entry['figure_id'][:8]} v{entry['version']}"
        self.images.append(dict(caption=label + f"{origin} · 2^(−ΔΔCt) · {t('均值', 'mean')} ± {spec['error'].upper()}",
                                png=base64.b64encode(raw["png"]).decode("ascii")))

    def matrix(self, m, run, top):
        from . import omics_plots
        t = self.t
        result, opts = run["result"], run["comparison"]
        kind = t("代谢组", "Metabolomics") if opts["kind"] == "metabolite" else t("基因表达", "Gene expression")
        label = self.tag + f"{kind} · {m['case']} / {m['control']} · "
        fc = ("2^(mean log₂ case − mean log₂ control)" if m["scale"] == "log2"
              else t("实验组均值 / 对照组均值", "case mean / control mean"))
        self.methods.append(label + t(
            f"输入尺度 {m['scale']}，FC = {fc}。按特征使用有效样本进行双侧 Welch t 检验，"
            f"对有效 p 值进行 Benjamini–Hochberg 校正。筛选条件为 FDR ≤ {m['fdr']} 且 "
            f"|log₂FC| ≥ log₂({_n(m['fold'])})。",
            f"On the {m['scale']} input scale, FC = {fc}. Two-sided Welch t tests used available samples "
            f"per feature. Benjamini–Hochberg adjustment covered all valid p values. Criteria: FDR ≤ "
            f"{m['fdr']} and |log₂FC| ≥ log₂({_n(m['fold'])})."))
        summary = label + t(f"共 {m['features']} 个特征，{m['tested']} 个可检验，{m['significant']} 个同时满足两个阈值。",
                            f"Of {m['features']} features, {m['tested']} were tested and {m['significant']} "
                            "met both thresholds.")
        self.summary.append(summary)
        self.results.append(summary)
        self.results.append(self.tag + t(
            f"{m['samples']} 个样本列，缺失 {m['missing']} 个观测值，未插补。{m['qc_flags']} 个特征带有提示。",
            f"{m['samples']} sample columns, {m['missing']} missing values without imputation. "
            f"{m['qc_flags']} features had flags."))
        if m["qc_flags"] or m["missing"] or m["tested"] < m["features"]:
            self.warnings.append(self.tag + t("请核对原始分析中的缺失、质控和未检验项。",
                                              "Review missing values, QC and untested features in the saved run."))
        if len(top) < m["features"]:
            self.warnings.append(self.tag + t("表格按 FDR 升序仅显示前 10 项，缺失值排在最后。",
                                              "Tables show the first 10 features by ascending FDR, missing values last."))
        feature = t("特征", "Feature")
        self.table(t("差异分析", "Differential results"),
                   [feature, "FC", "log₂FC", "p", "FDR", t("通过筛选", "Meets criteria")],
                   [[r["feature"], r["fc"], r["log2fc"], r["p"], r["fdr"],
                     t("是", "Yes") if r["significant"] else t("否", "No")] for r in top])
        self.table(t("有效样本与线性尺度质控", "Valid samples and QC on the linear scale"),
                   [feature, t("对照 n", "Control n"), t("实验 n", "Case n"), t("缺失", "Missing"),
                    "QC CV (%)", t("空白均值", "Blank mean")],
                   [[r[k] for k in ("feature", "n_control", "n_case", "missing", "qc_cv", "blank_mean")] for r in top])
        self.table(t("输入尺度上的均值差与未校正 95% 置信区间", "Input-scale mean differences and unadjusted 95% CIs"),
                   [feature, t("对照均值", "Control mean"), t("实验均值", "Case mean"),
                    t("差值", "Difference"), t("下限", "Lower"), t("上限", "Upper")],
                   [[r[k] for k in ("feature", "mean_control", "mean_case", "difference", "low", "high")] for r in top])
        self.interpretation.append(label + t(
            f"符合阈值的 {m['significant']} 项只代表本次筛选结果，不能仅凭 PCA 或筛选结果确认生物学意义。",
            f"The {m['significant']} features meeting both thresholds reflect this screen only. "
            "Neither screening nor PCA alone establishes biological relevance."))
        self.methods.append(self.tag + t(
            "PCA 与热图使用非空白样本中观测完整且可变的特征，按特征计算 z 分数。热图按输入标准差取前 30 项。",
            "PCA and heatmap used complete variable features across nonblank samples, standardized by feature. "
            "The heatmap shows up to 30 features ranked by input SD."))
        if "pc2" in m:
            self.results.append(self.tag + t("解释方差", "Explained variance") +
                                f" · PC1 {m['pc1']:.2%}, PC2 {m['pc2']:.2%}.")
        else:
            self.warnings.append(self.tag + t("无法生成二维 PCA。", "Two-dimensional PCA unavailable."))
        images = omics_plots.render(result, opts)["images"]
        available = {"pca": bool(result["pca"]["scores"]), "heatmap": bool(result["heatmap"]["values"]),
                     "volcano": any(r["log2fc"] is not None and r["fdr"] is not None for r in result["rows"])}
        for name, caption in (("pca", "PCA"), ("volcano", t("火山图", "Volcano plot")),
                              ("heatmap", t("热图", "Heatmap"))):
            if available[name]:
                self.images.append(dict(caption=label + caption, png=images[name]))
            elif name != "pca":
                self.warnings.append(self.tag + caption + t("无可绘制数据。", " has no plottable values."))

    def add(self, entry, run, extra, current):
        self.sources.append(entry)
        self.tag = f"[{entry['label']}] "
        if entry["revision"] != current["revision"]:
            self.warnings.append(self.tag + self.t(
                f"源修订 {entry['revision']}，当前修订 {current['revision']}。请核对实验设计。",
                f"Source revision {entry['revision']} differs from current revision {current['revision']}. "
                "Check the experimental design."))
        if entry["kind"] == "project":
            self.project(entry["metrics"], run)
        elif entry["kind"] == "qpcr":
            self.expression(entry, run, extra)
        else:
            self.matrix(entry["metrics"], run, extra)
        if sum(len(f["png"]) for f in self.images) > 6 * 1024 * 1024:
            raise ValueError("图形过大，请减少单次汇总的来源数量。")

    def document(self, current):
        style, t = self.selection["style"], self.t
        names = {"paper": t("论文初稿", "Manuscript draft"), "report": t("研究报告", "Research report"),
                 "meeting": t("组会汇报", "Lab meeting")}
        sections = []

        def section(heading, lines):
            text = "\n\n".join(lines)
            # The document editor reserves double brackets for explicit metric references.
            if "[[" in text or "]]" in text or len(text) > 100000:
                raise ValueError("来源正文过长或含保留的双括号，请检查来源名称和复核记录。")
            sections.append(dict(heading=heading, text=text))

        section(t("摘要", "Abstract") if style == "paper" else t("要点", "Summary"), self.summary)
        if style == "paper":
            section(t("引言", "Introduction"), [t(
                "[待补充] 研究问题、先验假设、已有研究与可核实的文献来源。",
                "[To be completed] State the research question, prespecified hypothesis and verified literature.")])
        section(t("方法", "Methods"), self.methods)
        section(t("结果", "Results"), self.results)
        planned_only = all(s["kind"] == "project" for s in self.sources)
        limitation = (t("只有设计记录，无法推断实验结果。", "Only a design was selected. No measured outcomes are available.")
                      if planned_only else t(
                          "各来源分别汇总。请核对独立样本、批次和缺失机制，未跨分析进行多重检验校正。",
                          "Sources were summarized separately. Check independence, batches and missingness. "
                          "No adjustment was made across analyses."))
        section(t("讨论与局限", "Discussion and limitations"), [
            *self.interpretation, limitation, t("[待补充] 结合区间宽度解释不确定性，讨论可能的混杂因素及验证方案。",
                          "[To be completed] Interpret uncertainty in light of interval widths. "
                          "Discuss confounding and plans for validation.")])
        section(t("下一步", "Next steps") if style == "meeting" else t("结论", "Conclusions"), [t(
            "以上范围限于所选记录，不能单独建立因果关系。[待作者确认] 对照原始数据核实研究问题与结论。",
            "The selected records alone cannot establish causation. [Author review] "
            "Verify conclusions against the research question and original data.")])
        section(t("来源索引", "Source index"), [
            f"[{s['label']}] {s['kind']} · {s['run_id']} · r{s['revision']} · SHA-256 {s['sha256']}"
            for s in self.sources])
        self.warnings.append(t("自动草稿，须由研究者复核。表中 — 表示未测定或无法计算。",
                               "Draft for researcher review. A dash indicates unavailable or undefined values."))
        return dict(title=f"{names[style]} · {current['title']}", language=self.selection["language"],
                    sections=sections, tables=self.tables, figures=self.images,
                    warnings=self.warnings, evidence=self.sources)


def generate(db, current, selection):
    records = list(_records(db, current, selection))
    draft = _Draft(selection)
    for entry, run, extra in records:
        draft.add(entry, run, extra, current)
    return draft.document(current)
