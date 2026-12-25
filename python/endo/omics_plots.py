"""Replay the exported figures with Python 3.12 and Matplotlib 3.10.7.

Run python -I replay.py beside figure-data.json and figure-spec.json. The script
creates replay/ and leaves the original plots intact. It uses saved analytical
results, not the input workbook. User labels are text, never code or TeX.
"""
import base64
import io
import json
import math
from pathlib import Path


def _spec(result, options):
    import matplotlib

    # Display underflow separately from finite values, one decade beyond the
    # smallest nonzero adjusted p or the significance threshold.
    positive = [row["fdr"] for row in result["rows"] if row["fdr"]]
    floor = min([options["fdr"], *positive]) / 10 or math.ulp(0.0)
    return {
        "version": 1, "matplotlib": matplotlib.__version__, "options": options,
        "pca": {"components": [1, 2], "explained_unit": "fraction"},
        "volcano": {"x": "log2fc", "y": "-log10(BH FDR)", "zero_floor": floor,
                    "up": "#bc4d28", "down": "#1766a5", "other": "#8f9caa"},
        "heatmap": {"unit": "row z-score", "order": "decreasing input SD",
                    "palette": "RdBu_r", "limit": 3},
        "group_colors": ["#08796f", "#c45424", "#6556a2", "#2873ab",
                         "#a64a83", "#967320", "#515f70", "#76a240"],
    }


def _label(text, limit=18):
    cleaned = " ".join(text.split())
    return cleaned if len(cleaned) <= limit else cleaned[:limit - 1] + "…"


def _empty(ax, message):
    ax.set_axis_off()
    ax.text(.5, .5, message, ha="center", va="center", transform=ax.transAxes, color="#536679")


def _pca(ax, data, spec):
    pca = data["pca"]
    scores = pca["scores"]
    ax.set_title(f'Principal components   /   {pca["features"]} features')
    if not scores or len(pca["explained"]) < 2:
        _empty(ax, "Two variable components are required.")
        return
    colors = spec["group_colors"]
    groups = list(dict.fromkeys(point["group"] for point in scores))
    ax.axhline(0, color="#bac8d4", lw=.75)
    ax.axvline(0, color="#bac8d4", lw=.75)
    for i, group in enumerate(groups):
        points = [p for p in scores if p["group"] == group]
        x, y = [p["pc1"] for p in points], [p["pc2"] for p in points]
        # No ambiguous recycled colors when every sample has its own group.
        color = colors[i] if len(groups) <= len(colors) else colors[0]
        ax.scatter(x, y, s=54, c=color, edgecolors="white", lw=.7,
                   label=f"{_label(group)}  ({len(points)})", zorder=3)
        if len(scores) <= 10:
            for point in points:
                ax.annotate(_label(point["sample"], 12), (point["pc1"], point["pc2"]),
                            xytext=(0, 6), textcoords="offset points", ha="center", fontsize=8)
    if len(groups) <= len(colors):
        # Explicit handles also preserve labels that start with an underscore.
        ax.legend(handles=list(ax.collections), loc="center left", bbox_to_anchor=(1, .5))
    else:
        ax.set_title(f'Principal components   /   {len(groups)} groups · colors disabled')
    ax.margins(x=.18, y=.15)
    ax.set_xlabel(f'PC1  ({pca["explained"][0]:.1%})')
    ax.set_ylabel(f'PC2  ({pca["explained"][1]:.1%})')


def _volcano(ax, data, spec):
    options, style = spec["options"], spec["volcano"]
    threshold = math.log2(options["fold"])
    floor = style["zero_floor"]
    rows = [r for r in data["rows"] if r["log2fc"] is not None and r["fdr"] is not None]
    ax.set_title(f'Differential abundance   /   {len(rows)} of {len(data["rows"])} features')
    if not rows:
        _empty(ax, "No features have both log₂ FC and adjusted p values.")
        return
    for x in {-threshold, threshold}:
        ax.axvline(x, color="#788896", ls="--", lw=.85)
    ax.axhline(-math.log10(options["fdr"]), color="#788896", ls="--", lw=.85)
    sets = {"other": [], "down": [], "up": []}
    for row in rows:
        key = "other"
        if row["significant"] and row["log2fc"] != 0:
            key = "up" if row["log2fc"] > 0 else "down"
        sets[key].append((row["log2fc"], -math.log10(max(row["fdr"], floor))))
    for key, subset in sets.items():
        if subset:
            x, y = zip(*subset)
            ax.scatter(x, y, s=19, c=style[key], alpha=.78, lw=0,
                       label=f"{key.title()}  ({len(subset)})")
    extent = 1.07 * max(.1, threshold, max(abs(row["log2fc"]) for row in rows))
    ax.set_xlim(-extent, extent)
    ax.set_ylim(bottom=-.02 * ax.get_ylim()[1])
    ax.legend(loc="center left", bbox_to_anchor=(1, .5),
              title=f'FDR ≤ {options["fdr"]:g}\n|log₂ FC| ≥ {threshold:.3g}')
    ax.set_xlabel(f'log₂ FC   ·   {_label(options["case"])} / {_label(options["control"])}')
    note = f"  (floor {floor:g})" if any(r["fdr"] < floor for r in rows) else ""
    ax.set_ylabel("−log₁₀ adjusted p" + note)


def _heatmap(ax, data, spec):
    matrix, style = data["heatmap"], spec["heatmap"]
    rows, cols = matrix["features"], matrix["samples"]
    ax.set_title(f'Feature profiles   /   {len(rows)} features · {len(cols)} samples')
    if not rows or not cols:
        _empty(ax, "No complete, variable features are available.")
        return
    limit = style["limit"]
    image = ax.imshow(matrix["values"], aspect="auto", interpolation="nearest",
                      cmap=style["palette"], vmin=-limit, vmax=limit)
    ax.figure.colorbar(image, ax=ax, label="Row z-score", extend="both", shrink=.72)
    ax.set_yticks(range(len(rows)), [_label(f, 24) for f in rows], fontsize=8)
    stride = math.ceil(len(cols) / 24)
    ax.set_xticks(range(0, len(cols), stride), [_label(s, 16) for s in cols[::stride]],
                  rotation=65, ha="right", fontsize=8)
    if stride > 1:
        ax.set_xlabel(f"Every {stride}th sample labeled")
    ax.tick_params(length=0)
    group_map = {s["sample"]: s["group"] for s in data.get("samples", [])}
    groups = list(dict.fromkeys(group_map.get(s) for s in cols))
    if None not in groups and len(groups) <= len(spec["group_colors"]):
        # Match PCA colors and show the actual group of each sample, including
        # interleaved QC samples. Keep columns in input order.
        colors = dict(zip(groups, spec["group_colors"]))
        handles = {}
        for index, sample in enumerate(cols):
            group = group_map[sample]
            handles[group] = ax.axvspan(index - .5, index + .5, ymin=1, ymax=1.018,
                                        lw=0, color=colors[group], clip_on=False)
        ax.figure.legend(handles=list(handles.values()), labels=[_label(g, 13) for g in groups],
                         ncol=min(4, len(groups)), loc="outside lower center", fontsize=8)


def _plots(data, spec, formats):
    from matplotlib import font_manager, rc_context
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    if spec["version"] != 1:
        raise ValueError("不支持该图形版本")
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    candidates = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Noto Sans CJK JP"]
    style = {"font.family": ["DejaVu Sans"] + [f for f in candidates if f in fonts][:1],
             "text.parse_math": False, "text.usetex": False, "font.size": 10,
             "axes.spines.top": False, "axes.spines.right": False,
             "axes.edgecolor": "#8397a6", "axes.titleweight": "bold",
             "axes.titlelocation": "left", "axes.titlepad": 16, "axes.titlecolor": "#173349",
             "legend.frameon": False, "legend.fontsize": 9, "svg.hashsalt": "endo-omics-v1"}
    with rc_context(style):
        for name, draw in (("pca", _pca), ("volcano", _volcano), ("heatmap", _heatmap)):
            height = 5
            if name == "heatmap":
                height = max(height, 2 + .22 * len(data["heatmap"]["features"]))
            fig = Figure(figsize=(8, height), layout="constrained")
            FigureCanvasAgg(fig)
            draw(fig.subplots(), data, spec)
            for fmt in formats:
                stream = io.BytesIO()
                metadata = {"svg": {"Date": None}, "pdf": {"CreationDate": None}}
                fig.savefig(stream, format=fmt, dpi=144, metadata=metadata.get(fmt))
                yield name, fmt, stream.getvalue()


def render(result, options):
    spec = _spec(result, options)
    images = {name: base64.b64encode(raw).decode("ascii")
              for name, _, raw in _plots(result, spec, ["png"])}
    return {"spec": spec, "images": images}


def _write_plots(result, spec, directory):
    paths = []
    for name, fmt, raw in _plots(result, spec, ["png", "svg", "pdf"]):
        path = directory / f"{name}.{fmt}"
        with path.open("xb") as stream:
            stream.write(raw)
        paths.append(path.name)
    return paths


def export(result, options, directory):
    """Write to a fresh, caller-managed staging directory."""
    directory = Path(directory)
    directory.mkdir(exist_ok=True)
    spec = _spec(result, options)
    paths = _write_plots(result, spec, directory)
    for name, data in (("figure-spec.json", spec), ("figure-data.json", result)):
        with (directory / name).open("x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
        paths.append(name)
    with (directory / "replay.py").open("xb") as stream:
        stream.write(Path(__file__).with_suffix(".py").read_bytes())
    return paths + ["replay.py"]


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    source = json.loads((root / "figure-data.json").read_text(encoding="utf-8"))
    settings = json.loads((root / "figure-spec.json").read_text(encoding="utf-8"))
    output = root / "replay"
    output.mkdir()
    _write_plots(source, settings, output)
