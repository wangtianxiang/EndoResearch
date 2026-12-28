"""Volume accounting for one compound in a common vehicle."""
import csv
import os
import tempfile
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path
from uuid import uuid4

from . import formulation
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
    all_counts = Counter(groups[w[0]] for w in layout["wells"] if w is not None)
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
        try:
            bounds = formulation.limits(mix)
            observations, curve = formulation.observations(mix, bounds, design["groups"])
        except ValueError as exc:
            return {"errors": [str(exc)]}
        if "stockLimit" in bounds and stock > bounds["stockLimit"]:
            errors.append("母液浓度超过母液溶解度上限。")
        needed = Decimal(0)
        for group in design["groups"]:
            key, label = group["id"], group["label"]
            target = Decimal(group["concentration"]) * TO_MM[group["unit"]]
            required = target * volume / addition
            needed += target * volume * all_counts[key] * factor * int(mix["events"])
            if required > stock:
                errors.append(f"{label} 所需加样液浓度超过母液浓度，无法稀释。")
            if "workingLimit" in bounds and required > bounds["workingLimit"]:
                errors.append(f"{label} 加样液 {display(required)} mM 超过加样液溶解度上限。")
            target_um = target * 1000
            if "finalLimit" in bounds and target_um > bounds["finalLimit"]:
                errors.append(f"{label} 目标 {display(target_um)} μM 超过终液溶解度上限。")
            deviation = ""
            measured = observations.get(key)
            if measured is not None:
                if "finalLimit" in bounds and measured > bounds["finalLimit"]:
                    errors.append(f"{label} 检测结果超过终液溶解度上限。")
                tolerance = bounds.get("tolerance" if target else "zeroTolerance")
                delta = abs(measured - target_um)
                deviation = display(delta * 100 / target_um) + "%" if target else display(delta) + " μM"
                if tolerance is None:
                    warnings.append(f"{label} 未填写适用的偏差上限，偏差 {deviation} 待复核。")
                elif delta > (tolerance * target_um / 100 if target else tolerance):
                    errors.append(f"{label} 检测浓度 {display(measured)} μM，偏差 {deviation} 超过上限。")
            count = counts[key]
            if not count or required > stock:
                continue
            batch = addition * count * factor
            source, diluent = split(batch, required, stock)
            if any(0 < part < minimum for part in (source, diluent, volume-addition)):
                warnings.append(f"{label} 单次配液组分低于最小移液量，请复核分配方式。")
            rows.append(dict(label=label, count=count, target=group["concentration"] + " " + group["unit"],
                             observed=display(measured) if measured is not None else "", deviation=deviation,
                             required=display(required), stock=display(source * times),
                             diluent=display(diluent * times), addition=display(batch * times),
                             medium=display((volume - addition) * count * factor * times)))
        demand = needed / stock
        available = bounds.get("inventory")
        if available is not None and needed > available * stock:
            errors.append(f"全部板累计需母液 {display(demand)} μL，库存不足，缺 {display(demand - available)} μL。")
        if errors:
            return {"errors": errors}
        missing = [formulation.FIELDS[k] for k in ("inventory", "stockLimit", "workingLimit", "finalLimit")
                   if k not in bounds]
        if not mix.get("conditions", "").strip():
            missing.append("溶解条件与依据")
        if missing:
            warnings.append("缺少" + "、".join(missing) + "。用量仅供预览，未完成可行性核对。")
        if observations and len(observations) != len(design["groups"]):
            warnings.append("仅部分组有检测结果，请补全或复核。")
        if not rows:
            warnings.append("本板无已分配样本。")
        quality = dict(inventory=mix.get("inventory", ""), demand=display(demand),
                       remaining=display(available - demand) if available is not None else "",
                       status="review" if warnings else "ready", curve=curve,
                       steps=formulation.checklist(project, plate, rows) if scope == "plate" and not warnings else [])
        return dict(errors=[], warnings=warnings, quality=quality, rows=rows, events=times, solvent=display(solvent),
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
                             "加样液(μL)", "培养基(μL)", "提示", "库存(μL)", "全部板累计母液(μL)",
                             "预计剩余(μL)", "母液上限(mM)", "加样液上限(mM)", "终液上限(μM)",
                             "条件与依据", "检测结果(μM)", "偏差", "校准", "本板操作清单"])
            check = report["quality"]
            for row in report["rows"]:
                values = [project["id"], project["revision"], f"板 {plate}" if scope == "plate" else "全部板",
                          report["events"], mix["compound"], mix["vehicle"], mix["stock"],
                          design["volume"], design["addition"], mix["overage"], report["solvent"],
                          row["label"], row["count"], row["target"], row["required"], row["stock"],
                          row["diluent"], row["addition"], row["medium"], "；".join(report["warnings"]),
                          check["inventory"], check["demand"], check["remaining"], mix.get("stockLimit", ""),
                          mix.get("workingLimit", ""), mix.get("finalLimit", ""), mix.get("conditions", ""),
                          row["observed"], row["deviation"], check["curve"],
                          "\n".join(f"□ {step}" for step in check["steps"]) if row is report["rows"][0] else ""]
                writer.writerow(map(safe_cell, values))
        os.replace(temp, directory / filename)
    finally:
        temp.unlink(missing_ok=True)
    return filename
