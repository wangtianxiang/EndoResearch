"""Independent checks for a single soluble compound. No instrument control or predicted solubilities."""
import re
from decimal import Decimal

from .design import number

FIELDS = {
    "inventory": "母液库存", "stockLimit": "母液溶解度上限", "workingLimit": "加样液溶解度上限",
    "finalLimit": "终液溶解度上限", "tolerance": "相对偏差上限", "zeroTolerance": "零浓度绝对偏差上限",
    "minR2": "最低 R²",
}


def limits(mix):
    result = {}
    for k, name in FIELDS.items():
        value = mix.get(k, "").strip()
        if not value:
            continue
        if not number(value):
            raise ValueError(f"{name}应为非负十进制数。")
        result[k] = Decimal(value)
    if "minR2" in result and not 0 < result["minR2"] <= 1:
        raise ValueError("最低 R² 需大于 0 且不超过 1。")
    return result


def scalar(value, signed=False):
    value = value.strip()
    if len(value) > 48 or not number(value[1:] if signed and value.startswith("-") else value):
        raise ValueError("请检查浓度或信号值。浓度需为非负十进制数。")
    return Decimal(value)


def curve(points, threshold):
    """Unweighted linear calibration of signal on concentration with an intercept."""
    pairs = []
    for line in points.splitlines():
        if not line.strip():
            continue
        parts = re.split(r"[,，\t]", line)
        if len(parts) != 2:
            raise ValueError("校准点每行填写浓度和信号，以逗号分隔。")
        pairs.append((scalar(parts[0]), scalar(parts[1], True)))
    levels = {x for x, _ in pairs}
    if len(levels) < 3 or len(pairs) > 100:
        raise ValueError("校准需要至少 3 种不同浓度，最多 100 个点。")
    if threshold is None:
        raise ValueError("请按已验证方法填写最低 R²。")
    n = len(pairs)
    sx, sy = sum(x for x, _ in pairs), sum(y for _, y in pairs)
    xx = n * sum(x*x for x, _ in pairs) - sx*sx
    yy = n * sum(y*y for _, y in pairs) - sy*sy
    xy = n * sum(x*y for x, y in pairs) - sx*sy
    if not xy or xy*xy < threshold * xx * yy:
        raise ValueError("校准曲线无斜率或 R² 低于阈值，无法反算。")
    slope = xy / xx
    intercept = (sy - slope*sx) / n
    detail = (f"线性校准 · {n} 点 · 信号 = {slope:.8g} × 浓度 + ({intercept:.8g}) · "
              f"R² = {xy*xy / (xx*yy):.8g} · 范围 {min(levels)}–{max(levels)} μM")

    def invert(signal):
        # Keep exact sums until the final division to preserve calibration endpoints.
        numerator = (n*signal - sy)*xx + sx*xy
        denominator = n*xy
        concentration = numerator / denominator
        if not min(levels) <= concentration <= max(levels):
            raise ValueError("读数反算浓度超出校准范围，禁止外推。")
        return concentration

    return invert, detail


def observations(mix, allowed, groups):
    measured, readings, points = (mix.get(k, "").strip() for k in ("measured", "readings", "calibration"))
    if measured and (readings or points):
        raise ValueError("请在直接实测和校准反算之间选择一种，清空另一种输入。")
    if bool(readings) != bool(points):
        raise ValueError("校准点和样本信号须配套输入。")
    invert, detail = curve(points, allowed.get("minR2")) if points else (None, "")
    names = {g["label"].strip(): g["id"] for g in groups}
    results = {}
    for line in (measured or readings).splitlines():
        if not line.strip():
            continue
        name, sep, value = line.rpartition("=")
        key = names.get(name.strip())
        if not sep or not key or key in results:
            raise ValueError("每行用“完整组名=数值”，请核对组名并去除重复。")
        results[key] = invert(scalar(value, True)) if invert else scalar(value)
    return results, detail


def checklist(project, plate, rows):
    design, layout = project["design"], project["layout"]
    m = design["mix"]
    cols, size = layout["cols"], int(design["plate"])
    labels = {g["id"]: g["label"] for g in design["groups"]}
    groups = {s["id"]: labels[s["group_id"]] for s in project["roster"]["samples"]}
    positions = {label: [] for label in labels.values()}
    for i, well in enumerate(layout["wells"][(plate - 1) * size:plate * size]):
        if well is not None:
            r, c = divmod(i, cols)
            positions[groups[well[0]]].append(f"{chr(65 + r)}{c + 1}")
    steps = [
        f"按批准的操作规程核对 {m['compound']}、批号、{m['stock']} mM 母液与 {m['vehicle']}。"
        f"复核溶解条件与资料来源：{m['conditions']}。",
        f"按第 {plate} 板图核对方向、孔位与组别。为各组分别标记容器，下列各组总量已含 {m['overage']}% 余量。",
    ]
    for row in rows:
        wells = "、".join(positions[row["label"]])
        steps.append(f"{row['label']} · {row['count']} 孔（{wells}） · 目标 {row['target']}。"
                     f"量取母液 {row['stock']} μL 与同溶剂比例的稀释液 {row['diluent']} μL，"
                     f"得加样液 {row['addition']} μL（{row['required']} mM）。"
                     f"另备基液 {row['medium']} μL。核对无析出后再分配。")
    steps += [
        f"对照板图逐孔核对组名。每个已分配孔使用 {design['addition']} μL 对应加样液，"
        f"以基液补足至 {design['volume']} μL。空孔保持空置。",
        "记录实际用量与余量，按已验证的检测方法记录浓度。发现析出、偏差或错位请停止并复核。",
    ]
    return steps


def suggest_addition(design):
    """Smallest 0.001 μL increment meeting concentration and solvent constraints."""
    from decimal import ROUND_CEILING, localcontext
    from .mix import TO_MM

    with localcontext() as ctx:
        ctx.prec = 512
        m = design["mix"]
        fields = [design["volume"], *(m[k] for k in ("stock", "minimum", "vehiclePct", "mediumPct", "limit"))]
        if not all(number(x) for x in fields) or not all(number(g["concentration"]) and g["unit"] in TO_MM
                                                         for g in design["groups"]):
            raise ValueError("缺少有效的配液参数或组浓度。")
        volume, stock, minimum, vehicle, medium, maximum = map(Decimal, fields)
        allowed = limits(m)
        ceiling = min(stock, allowed.get("workingLimit", stock))
        if min(volume, stock, minimum) <= 0 or max(vehicle, medium, maximum) > 100:
            raise ValueError("请核对终体积、母液浓度、最小移液量与溶剂比例。")
        highest = max(Decimal(g["concentration"]) * TO_MM[g["unit"]] for g in design["groups"])
        if ceiling < highest or stock > allowed.get("stockLimit", stock) or (
                "finalLimit" in allowed and highest*1000 > allowed["finalLimit"]):
            raise ValueError("浓度超过母液或溶解度限制，无法推荐加样体积。")
        lower = max(minimum, highest * volume / ceiling if ceiling else Decimal(0))
        if medium > maximum and vehicle < medium:
            lower = max(lower, (medium - maximum) * volume / (medium - vehicle))
        value = lower.quantize(Decimal("0.001"), rounding=ROUND_CEILING)
        if value > volume or vehicle*value + medium*(volume-value) > maximum*volume:
            raise ValueError("没有同时满足终体积、溶剂上限与最小移液量的加样体积。")
        return format(value.normalize(), "f")
