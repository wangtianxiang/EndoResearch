"""Printable snapshot of a saved layout and the existing single-plate summary."""
from pathlib import Path
import tempfile
from uuid import uuid4

from . import mix
from .figures import report_font


def export(directory, project, report, plate):
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    from matplotlib.patches import Circle

    layout = project["layout"]
    rows, cols = layout["rows"], layout["cols"]
    size = rows * cols
    offset = (plate - 1) * size
    groups = {g["id"]: (i, g["label"]) for i, g in enumerate(project["design"]["groups"], 1)}
    prefix = {g["id"]: g.get("prefix") or f"G{i}" for i,g in enumerate(project["design"]["groups"],1)}
    samples = {s["id"]: s for s in project["roster"]["samples"]}
    numbers = {name: i for i, name in groups.values()}
    palette = ["#b6e7de", "#d4defd", "#ffdfab", "#e8d3f9", "#fecdd3", "#cae8ad"]
    font = report_font()
    name = f"plate-{plate}-r{project['revision']}-{uuid4()}"
    directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp, rc_context({
            "font.family": font, "pdf.fonttype": 3 if font.startswith("Noto Sans CJK") else 42, "svg.fonttype": "path",
            "text.usetex": False, "text.parse_math": False}):
        stage = Path(tmp) / name
        stage.mkdir()
        csv = mix.export(stage, project, report, "plate", plate)
        (stage / csv).rename(stage / "summary.csv")
        table = [["Group", "Count", "Target", "Stock (μL)", "Diluent (μL)", "Addition (μL)", "Medium (μL)"]]
        for row in report["rows"]:
            table.append([f"G{numbers[row['label']]} · {row['label']}", row["count"], row["target"],
                          row["stock"], row["diluent"], row["addition"], row["medium"]])
        height = 8 + len(table) * .38
        fig = Figure(figsize=(14, height))
        fig.suptitle(f"Plate {plate} / {project['roster']['plates']}    ·    Revision {project['revision']}"
                     "    ·    A1 top left    ·    * locked", y=1-.34/height)
        ax = fig.add_axes([.05, 1-7.35/height, .90, 6.55/height], aspect="equal")
        ax.set(xlim=(-.9, cols-.5), ylim=(rows-.5, -.9))
        ax.axis("off")
        for j, well in enumerate(layout["wells"][offset:offset+size]):
            y, x = divmod(j, cols)
            letter = chr(65 + y)
            if not x:
                ax.text(-.7, y, letter, ha="center", va="center")
            if not y:
                ax.text(x, -.7, str(x+1), ha="center", va="center")
            label = f"{letter}{x+1}" + ("*" if offset+j in layout["locked"] else "")
            color = "#f5f8fa"
            if project["design"].get("plan", {}).get("edge") and (x in (0,cols-1) or y in (0,rows-1)):
                label += "\nReserved"
            if well:
                sample = samples[well[0]]
                group, _ = groups[sample["group_id"]]
                color = palette[(group-1) % len(palette)]
                label += f"\n{prefix[sample['group_id']]}-{sample['index']}\n#{well[1]}"
            ax.add_patch(Circle((x, y), .46, facecolor=color, edgecolor="#aebfc9"))
            ax.text(x, y, label, ha="center", va="center", fontsize=min(16, 64 / rows))
        grid = fig.add_axes([.03, .4/height, .94, len(table)*.38/height])
        grid.axis("off")
        cells = grid.table(cellText=table, cellLoc="center", bbox=[0, 0, 1, 1],
                           colWidths=[.25, .08, .15, .13, .13, .13, .13])
        for (r, c), cell in cells.get_celld().items():
            cell.set_edgecolor("#dce6eb")
            if not r:
                cell.set_facecolor("#edf2f5")
            elif not c:
                cell.set_facecolor(palette[(numbers[report["rows"][r-1]["label"]]-1) % len(palette)])
        for fmt in ("svg", "pdf"):
            fig.savefig(stage / ("layout." + fmt))
        stage.rename(directory / name)
    return [name + "/" + file for file in ("layout.svg", "layout.pdf", "summary.csv")]
