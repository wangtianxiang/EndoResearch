"""Volume accounting for one compound in a common vehicle."""
import csv
import os
import tempfile
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path
from uuid import uuid4

from .design import number

TO_MM = {"nM": Decimal("0.000001"), "μM": Decimal("0.001"), "mM": Decimal(1)}


def display(value):
    # Retain small positive amounts even below the normal display precision.
    return format(Decimal(format(value, ".10g")).normalize(), "f")


def split(total, required, stock):
    if not 0 <= required <= stock or stock <= 0:
        raise ValueError
    amount = total * required / stock
    return amount, total - amount


def calculate(project, scope, plate):
    design = project["design"]
    layout = project["layout"]
    if not layout or project["roster"]["errors"]:
        return {"errors": ["请先完成实验设计与排板。"]}
    mix = design["mix"]
    if scope not in ("plate", "all", "events"):
        raise ValueError
    if type(plate) is not int or not 1 <= plate <= project["roster"]["plates"]:
        raise ValueError
    if not mix["compound"].strip() or not mix["vehicle"].strip():
        return {"errors": ["请填写化合物和溶剂名称。"]}
    numeric = ("stock", "overage", "vehiclePct", "mediumPct", "limit", "minimum")
    if not all(number(mix[k]) for k in numeric):
        return {"errors": ["请填写非负十进制配液参数。"]}
    stock, extra, vehicle, medium, limit, minimum = (Decimal(mix[k]) for k in numeric)
    if stock <= 0 or minimum <= 0 or max(vehicle, medium, limit) > 100:
        return {"errors": ["母液浓度和最小移液量须大于零，溶剂比例与上限不得超过 100%。"]}
    if not mix["events"].isascii() or not mix["events"].isdigit() or not 1 <= int(mix["events"]) <= 999:
        return {"errors": ["实际加药次数需为 1 至 999 的整数。"]}

    size = int(design["plate"])
    wells = layout["wells"]
    if scope == "plate":
        wells = wells[(plate - 1) * size:plate * size]
    groups = {s["id"]: s["group_id"] for s in project["roster"]["samples"]}
    counts = Counter(groups[w[0]] for w in wells if w is not None)
    times = int(mix["events"]) if scope == "events" else 1
    with localcontext() as ctx:
        ctx.prec = 512
        volume, addition = Decimal(design["volume"]), Decimal(design["addition"])
        solvent = (vehicle * addition + medium * (volume - addition)) / volume
        if solvent > limit:
            return {"errors": [f"终溶剂比例 {display(solvent)}% 超过上限 {mix['limit']}%，请调整设计。"]}
        rows, errors, warnings = [], [], []
        if addition < minimum:
            warnings.append("单孔加样低于最小移液量，请按组预混或调整设计。")
        factor = 1 + extra / 100
        for group in design["groups"]:
            count = counts[group["id"]]
            if not count:
                continue
            target = Decimal(group["concentration"]) * TO_MM[group["unit"]]
            required = target * volume / addition
            if required > stock:
                errors.append(f"{group['label']} 所需加样液浓度超过母液浓度，无法稀释。")
                continue
            batch = addition * count * factor
            source, diluent = split(batch, required, stock)
            if any(0 < part < minimum for part in (source, diluent)):
                warnings.append(f"{group['label']} 单次配液组分低于最小移液量，请扩大预混批量。")
            rows.append(dict(label=group["label"], count=count,
                             target=group["concentration"] + " " + group["unit"],
                             required=display(required), stock=display(source * times),
                             diluent=display(diluent * times), addition=display(batch * times),
                             medium=display((volume - addition) * count * factor * times)))
        if errors:
            return {"errors": errors}
        return dict(errors=[], warnings=warnings, rows=rows, events=times, solvent=display(solvent),
                    total=display(volume * sum(counts.values()) * factor * times))


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(directory, project, report, scope, plate):
    design = project["design"]
    mix = design["mix"]
    filename = f"mix-r{project['revision']}-{uuid4()}.csv"
    directory.mkdir(exist_ok=True)
    output = tempfile.NamedTemporaryFile(dir=directory, delete=False, mode="w", newline="",
                                         encoding="utf-8-sig")
    temp = Path(output.name)
    try:
        with output as stream:
            writer = csv.writer(stream)
            writer.writerow(["项目ID", "修订", "范围", "次数", "化合物", "溶剂", "母液(mM)",
                             "每孔终体积(μL)", "每孔加样(μL)", "余量(%)", "终溶剂(%)",
                             "组名", "孔数", "终浓度", "加样液(mM)", "母液(μL)", "稀释液(μL)",
                             "加样液(μL)", "培养基(μL)", "提示"])
            for row in report["rows"]:
                values = [project["id"], project["revision"], f"板 {plate}" if scope == "plate" else "全部板",
                          report["events"], mix["compound"], mix["vehicle"], mix["stock"],
                          design["volume"], design["addition"], mix["overage"], report["solvent"],
                          row["label"], row["count"], row["target"], row["required"], row["stock"],
                          row["diluent"], row["addition"], row["medium"], "；".join(report["warnings"])]
                writer.writerow(map(safe_cell, values))
        os.replace(temp, directory / filename)
    finally:
        temp.unlink(missing_ok=True)
    return filename
