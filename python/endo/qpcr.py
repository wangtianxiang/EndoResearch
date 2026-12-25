"""Deterministic expression plate layout and volume accounting."""
from decimal import Decimal
import re


def defaults():
    return dict(size="384", targets="Target A, Target B", reference="36B4", scope="all",
                repeats="2", ntc="0", reaction="20", mix="10", primers="1",
                template="2", stock="40", extra="10")


def check(config):
    if not isinstance(config, dict) or config.keys() != defaults().keys():
        raise ValueError
    if any(not isinstance(v, str) or len(v) > 100 or "\0" in v for v in config.values()):
        raise ValueError
    return config


def layout(samples, targets, ref, size, repeats, controls, scope):
    # Keep each replicate block together. Pack whole assays where possible.
    per_sample = repeats * (1 if scope == "all" else 2)
    reserved = (len(samples) * repeats if scope == "all" else 0) + 2 * controls
    batch = (size - reserved) // per_sample
    if batch < 1:
        return []
    plates = []
    for start in range(0, len(samples), batch):
        subset = samples[start:start + batch]
        refs = samples if scope == "all" else subset
        available = size - len(refs) * repeats - controls
        width = available // (len(subset) * repeats + controls)
        for i in range(0, len(targets), width):
            plates.append([(ref, refs)] + [(gene, subset) for gene in targets[i:i + width]])
    return plates


def plan(project, page):
    p = project["design"]["qpcr"]
    samples = project["roster"]["samples"]
    targets = [s.strip() for s in re.split("[,，]", p["targets"])]
    ref = p["reference"].strip()
    names = [ref, *targets]
    if not samples:
        return dict(errors=["请先完成有效的样本设计。"])
    if not all(names) or len(targets) > 32 or len(set(s.casefold() for s in names)) != len(names):
        return dict(errors=["请填写内参和 1–32 个目标，名称不能重复。"])
    if (p["size"] not in ("96", "384") or p["scope"] not in ("all", "local")
            or not re.fullmatch("[1-9]|1[0-2]", p["repeats"])
            or not re.fullmatch("[0-9]|1[0-2]", p["ntc"])):
        return dict(errors=["检查板型、内参范围、技术复孔 (1–12) 和每基因 NTC 孔数 (0–12)。"])
    keys = ("reaction", "mix", "primers", "template", "stock", "extra")
    if any(not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6})?", p[k]) for k in keys):
        return dict(errors=["体积和余量须为非负数，整数和小数各至多六位。"])
    total, mix, primers, template, stock, extra = (Decimal(p[k]) for k in keys)
    water = total - mix - primers - template
    if min(mix, primers, template) <= 0 or extra > 100:
        return dict(errors=["请填写正的预混液、引物和模板体积，余量上限为 100%。"])
    if water < 0:
        return dict(errors=["组分超过反应总体积，水量不能为负。"])
    size, repeats, controls = (int(p[k]) for k in ("size", "repeats", "ntc"))
    plates = layout(samples, targets, ref, size, repeats, controls, p["scope"])
    if not plates:
        return dict(code="CAPACITY", errors=["容量不足，内参和 NTC 预留后无法容纳一组目标复孔。请调整板型或内参范围。"])
    if type(page) is not int or not 1 <= page <= len(plates):
        raise ValueError
    counts = dict.fromkeys((s["id"] for s in samples), 0)
    for plate in plates:
        for _, subset in plate:
            for sample in subset:
                counts[sample["id"]] += repeats
    balances = [dict(sample_id=key, used=str(n * template), remaining=str(stock - n * template))
                for key, n in counts.items()]
    short = sum(n * template > stock for n in counts.values())
    warnings = [f"{short} 个样本模板库存不足。"] if short else []
    if controls and len(plates) > len(layout(samples, targets, ref, size, repeats, 0, p["scope"])):
        warnings.append("增加 NTC 后原板数容量不足，已自动拆板。")
    cols = 12 if size == 96 else 24
    wells, recipes = [], []
    for gene, subset in plates[page - 1]:
        count = len(subset) * repeats + controls
        factor = count * (1 + extra / 100)
        recipes.append(dict(assay_id=gene, count=count, mix=str(mix * factor),
                            primers=str(primers * factor), water=str(water * factor),
                            ntc_water=str(template * controls)))
        for sample in [*subset, None]:
            role = "ntc" if sample is None else "reference" if gene == ref else "target"
            for k in range(controls if sample is None else repeats):
                row, col = divmod(len(wells), cols)
                wells.append(dict(well=f"{chr(65 + row)}{col + 1}", assay_id=gene, role=role,
                                  sample_id=sample["id"] if sample else None, tech_index=k + 1))
    return dict(errors=[], warnings=warnings, plate=page, plate_count=len(plates), cols=cols,
                wells=wells, balances=balances, recipes=recipes, water=str(water))
