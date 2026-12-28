"""Generate a reproducible sample roster from a versioned design draft."""
import re
from decimal import Decimal
from uuid import UUID, uuid5

from . import qpcr, plates


MIX_NOTES = {"measured", "calibration", "readings"}
MIX_OPTIONS = MIX_NOTES | {"inventory", "stockLimit", "workingLimit", "finalLimit", "conditions",
                           "tolerance", "zeroTolerance", "minR2"}


def mix_defaults():
    return dict(compound="示例化合物", vehicle="乙醇", stock="100", overage="10",
                vehiclePct="100", mediumPct="0", limit="0.1", minimum="0.1", events="1")


def defaults(experiment):
    groups = [
        dict(id=str(uuid5(UUID(experiment), f"group:{index}")), label=label,
             concentration=value, unit="μM")
        for index, (label, value) in enumerate([
            ("对照组", "0"), ("处理组 A", "5"), ("处理组 B", "10"), ("处理组 C", "25")
        ])
    ]
    return dict(source="", period="", batch="", n="6", repeats="1", plate="12",
                volume="1000", addition="1", groups=groups, mix=mix_defaults(), qpcr=qpcr.defaults())


def check_shape(design):
    """Allow incomplete field edits, but never persist unusable structures."""
    keys = {"source", "period", "batch", "n", "repeats", "plate", "volume", "addition"}
    if not isinstance(design, dict) or set(design) - {"mix", "qpcr", "plan"} != keys | {"groups"}:
        raise ValueError
    mix = design.get("mix", mix_defaults())
    if not isinstance(mix, dict) or mix.keys() - MIX_OPTIONS != mix_defaults().keys():
        raise ValueError
    if any(not isinstance(mix[k], str) or len(mix[k]) > 8192 or "\0" in mix[k]
           for k in mix.keys() & MIX_NOTES):
        raise ValueError
    if "plan" in design:
        plan = design["plan"]
        if (not isinstance(plan, dict) or plan.keys() != {"seed", "edge", "distribution"}
                or type(plan["edge"]) is not bool or type(plan["seed"]) is not int
                or not 0 <= plan["seed"] <= 2147483647
                or plan["distribution"] not in ("normal", "together", "separate")):
            raise ValueError
    groups = design["groups"]
    if not isinstance(groups, list) or not 1 <= len(groups) <= 32:
        raise ValueError
    values = [design[k] for k in keys] + [mix[k] for k in mix if k not in MIX_NOTES]
    seen = set()
    for group in groups:
        if not isinstance(group, dict) or set(group) - {"n", "repeats", "prefix", "conditions"} != {"id", "label", "concentration", "unit"}:
            raise ValueError
        key = group["id"]
        if not isinstance(key, str) or str(UUID(key)) != key or key in seen:
            raise ValueError
        seen.add(key)
        conditions = group.get("conditions", {})
        if not isinstance(conditions, dict) or len(conditions) > 6:
            raise ValueError
        values.extend([*conditions.keys(), *conditions.values()])
        values.extend(v for k,v in group.items() if k != "conditions")
    if any(not isinstance(v, str) or len(v) > 100 or "\0" in v for v in values):
        raise ValueError
    return dict(design, mix=mix, qpcr=qpcr.check(design.get("qpcr", qpcr.defaults())))


def number(value):
    return bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value))


def generate(experiment, design):
    errors = []
    for key, label, maximum in (("n", "每组独立样本数", 100), ("repeats", "技术重复", 12)):
        value = design[key]
        if not re.fullmatch(r"[0-9]+", value) or not 1 <= int(value) <= maximum:
            errors.append(f"{label}需为 1 至 {maximum} 的整数")
    if design["plate"] not in ("6", "12", "24", "48", "96"):
        errors.append("请选择支持的培养板规格")
    if not all(number(design[k]) for k in ("volume", "addition")) or not (
        0 < Decimal(design["addition"]) <= Decimal(design["volume"])
    ):
        errors.append("加样体积须大于零且不能超过每孔终体积")
    labels = set()
    codes = set()
    for i, group in enumerate(design["groups"], 1):
        label = group["label"].strip().casefold()
        if not label or label in labels:
            errors.append(f"第 {i} 组名称为空或重复")
        labels.add(label)
        prefix = group.get("prefix") or f"G{i}"
        if (prefix.casefold() in codes or not re.fullmatch(r"[\w.-]{1,12}",prefix)):
            errors.append(f"第 {i} 组样本前缀重复或无效（最多 12 个字符）")
        codes.add(prefix.casefold())
        for k, maximum in (("n", 100), ("repeats", 12)):
            v = group.get(k)
            if v and (not re.fullmatch(r"[0-9]+",v) or not 1 <= int(v) <= maximum):
                errors.append(f"第 {i} 组 {k} 须为 1 至 {maximum} 的整数")
        if not number(group["concentration"]) or group["unit"] not in ("nM", "μM", "mM"):
            errors.append(f"第 {i} 组需填写非负浓度和有效单位")
    if errors:
        return {"errors": errors, "samples": []}

    samples = []
    namespace = UUID(experiment)
    wells = 0
    for group in design["groups"]:
        count = int(group.get("n") or design["n"])
        wells += count * int(group.get("repeats") or design["repeats"])
        for index in range(1, count + 1):
            key = str(uuid5(namespace, f'{group["id"]}:{index}'))
            samples.append(dict(id=key, group_id=group["id"], index=index))
    try:
        capacity = plates.capacity(design)
        count = plates.required_count(design, samples)
    except ValueError as exc:
        return dict(errors=[str(exc) or "板型与排板条件不兼容"], samples=[])
    return dict(errors=[], samples=samples, wells=wells, plates=count, spare=count * capacity - wells)
