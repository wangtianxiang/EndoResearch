"""Generate a reproducible sample roster from a versioned design draft."""
import re
from decimal import Decimal
from uuid import UUID, uuid5

from . import qpcr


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
    if not isinstance(design, dict) or set(design) - {"mix", "qpcr"} != keys | {"groups"}:
        raise ValueError
    mix = design.get("mix", mix_defaults())
    if not isinstance(mix, dict) or mix.keys() != mix_defaults().keys():
        raise ValueError
    groups = design["groups"]
    if not isinstance(groups, list) or not 1 <= len(groups) <= 32:
        raise ValueError
    values = [design[k] for k in keys] + list(mix.values())
    seen = set()
    for group in groups:
        if not isinstance(group, dict) or set(group) != {"id", "label", "concentration", "unit"}:
            raise ValueError
        key = group["id"]
        if not isinstance(key, str) or str(UUID(key)) != key or key in seen:
            raise ValueError
        seen.add(key)
        values.extend(group.values())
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
    for i, group in enumerate(design["groups"], 1):
        label = group["label"].strip().casefold()
        if not label or label in labels:
            errors.append(f"第 {i} 组名称为空或重复")
        labels.add(label)
        if not number(group["concentration"]) or group["unit"] not in ("nM", "μM", "mM"):
            errors.append(f"第 {i} 组需填写非负浓度和有效单位")
    if errors:
        return {"errors": errors, "samples": []}

    samples = []
    namespace = UUID(experiment)
    for group in design["groups"]:
        for index in range(1, int(design["n"]) + 1):
            key = str(uuid5(namespace, f'{group["id"]}:{index}'))
            samples.append(dict(id=key, group_id=group["id"], index=index))
    wells = len(samples) * int(design["repeats"])
    capacity = int(design["plate"])
    plates = (wells + capacity - 1) // capacity
    return dict(errors=[], samples=samples, wells=wells, plates=plates, spare=plates * capacity - wells)
