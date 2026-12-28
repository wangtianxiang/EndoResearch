"""Local, deterministic plate proposals. No provider may directly mutate a project."""
import itertools
import json
from copy import deepcopy
from uuid import UUID, uuid5

from . import audit, design, plates, mix
from .plate_tools import error

READ = {"plate.preview", "plate.templates"}
PLAN = dict(seed=42, edge=False, distribution="normal")
FIELDS = {"n", "plate", "repeats", "volume", "addition", "groups", "mix"}


def catalog(db):
    entries = []
    if audit.exists(db, "plate_templates"):
        entries = [dict(name=name, revision=revision) for name, revision in
                   db.execute("SELECT name,revision FROM plate_templates ORDER BY rowid DESC")]
    return {"blueprints": entries}


def save(db, current, request, scoped):
    name = request["template"]
    if not (request.get("request_id") and current["layout"] and isinstance(name, str)
            and name.strip() and name.isprintable() and len(name) <= 80):
        return error("INVALID_TEMPLATE", "template", "请先完成排板并输入有效模板名。")
    name = name.strip()
    db.execute("CREATE TABLE IF NOT EXISTS plate_templates(name TEXT PRIMARY KEY, revision INTEGER NOT NULL)")
    if db.execute("SELECT 1 FROM plate_templates WHERE name=?", (name,)).fetchone():
        return error("DUPLICATE_TEMPLATE", "template", "已有同名模板，请另存。")
    db.execute("INSERT INTO plate_templates VALUES(?,?)", (name, current["revision"]))
    result = dict(blueprint=name, saved_revision=current["revision"])
    audit.record(db, request, current["revision"], scoped, result)
    return result


def expand(current, groups, factors):
    if (not isinstance(factors, list) or len(factors) > 6 or not isinstance(groups, list)
            or not 1 <= len(groups) <= 32):
        raise ValueError("请检查分组和因素。")
    axes = {}
    count = len(groups)
    for axis in factors:
        if not isinstance(axis, dict) or axis.keys() != {"name", "levels"}:
            raise ValueError
        name, levels = axis["name"], axis["levels"]
        if not isinstance(levels, list) or not 1 <= len(levels) <= 32 or name in axes:
            raise ValueError("因素名不可重复，每个因素至少要有一个水平。")
        if not all(isinstance(s,str) and s.strip() and len(s) <= 40 and s.isprintable() for s in [name,*levels]):
            raise ValueError("因素名和水平不能为空或超过 40 字。")
        levels = [s.strip() for s in levels]
        if len({s.casefold() for s in levels}) != len(levels):
            raise ValueError("同一因素的水平不能重复。")
        axes[name] = levels
        count *= len(levels)
    if count > 32:
        raise ValueError(f"交叉后有 {count} 组，超过 32 组上限。请减少因素水平。")
    result = []
    for g in groups:
        if not isinstance(g,dict) or not {"label","concentration","unit"} <= g.keys():
            raise ValueError("每个分组需有名称、终浓度与单位。")
        for k, values in enumerate(itertools.product(*axes.values()), 1):
            group = dict(g)
            group.pop("id",None)
            if axes:
                conditions = dict(zip(axes,values))
                if set(conditions) & set(group.get("conditions",{})):
                    raise ValueError("当前分组已有同名因素，请先恢复基础分组或另选因素。")
                group["conditions"] = {**group.get("conditions",{}), **conditions}
                group["label"] += "".join(f" · {a}={b}" for a,b in conditions.items())
                if group.get("prefix"):
                    group["prefix"] += f".{k}"
            existing = next((v["id"] for v in current["design"]["groups"] if all(
                v.get(a)==group.get(a) for a in ("label","unit","concentration","conditions"))), None)
            group["id"] = existing or str(uuid5(UUID(current["experiment_id"]),
                f"proposal:{current['revision']}:{len(result)}:{audit.fingerprint(group, False)}"))
            result.append(group)
    return result


def propose(db, current, proposal):
    if not isinstance(proposal, dict) or not proposal:
        raise ValueError("请提供设计要求。")
    old = current["design"]
    draft = deepcopy(old)
    notes = []
    layout = current["layout"]
    if "template" in proposal:
        from .projects import snapshot
        if set(proposal) != {"template"}:
            raise ValueError
        version = next((e["revision"] for e in catalog(db)["blueprints"] if e["name"] == proposal["template"]), None)
        if version is None:
            raise ValueError("找不到该模板。")
        base = snapshot(db, current["id"], version)
        original = base["design"]
        draft.update({k: deepcopy(original[k]) for k in FIELDS})
        draft["plan"] = original.get("plan", PLAN)
        for key in ("inventory", *design.MIX_NOTES):
            draft["mix"].pop(key,None)
        notes.append("模板复用原分组、排板和锁孔，不复制库存或实测数据，请重新核实。")
        proposed = base["layout"]
        if not proposed:
            raise ValueError("模板排板与当前版本不兼容。")
    else:
        if "prompt" in proposal:
            from .plate_language import parse
            if set(proposal) != {"prompt"} or not isinstance(proposal["prompt"],str):
                raise ValueError
            spec = parse(proposal["prompt"])
            notes.append("未说明的字段沿用当前设计。请逐项核对识别结果、板位及配液参数。")
        else:
            if "groupCount" in proposal:
                raise ValueError
            spec = proposal
        if not spec or spec.keys() - FIELDS - PLAN.keys() - {"mode","factors","groupCount","autoAddition"}:
            raise ValueError("请检查排板参数或补充分组信息。")
        if type(spec.get("autoAddition", False)) is not bool or not isinstance(spec.get("factors", []), list):
            raise ValueError
        draft.update({k: spec[k] for k in FIELDS - {"groups","mix"} if k in spec})
        draft["plan"] = {**PLAN,**old.get("plan",{}),**{k:spec[k] for k in PLAN if k in spec}}
        if "mix" in spec:
            fields = spec["mix"]
            if not isinstance(fields, dict) or fields.keys() & design.MIX_NOTES:
                raise ValueError
            draft["mix"].update(fields)
        if "groupCount" in spec and spec["groupCount"] != len(old["groups"]):
            raise ValueError("分组数量改变，请明确列出各组终浓度和单位，或先在分组表调整组数。")
        groups = spec.get("groups",old["groups"])
        if "groups" in spec and (not isinstance(groups, list) or any(
                not isinstance(g, dict) or "id" in g or "conditions" in g for g in groups)):
            raise ValueError
        if "groups" in spec or spec.get("factors"):
            draft["groups"] = expand(current,groups,spec.get("factors",[]))
        elif any(g.get(k) for g in groups for k in ("n","repeats") if k in spec):
            notes.append("部分组独立设置了样本数或技术重复，优先使用各组设置。")
        if any(draft[k] != old[k] for k in FIELDS) or spec.get("autoAddition"):
            for key in design.MIX_NOTES:
                if draft["mix"].pop(key,None):
                    notes.append("方案变更，已移除旧的浓度复核输入。")
        draft = design.check_shape(draft)
        if spec.get("autoAddition") is True:
            from .formulation import suggest_addition
            draft["addition"] = suggest_addition(draft)
            notes.append("已按输入的上限和最小移液量建议加样体积。")
        # Adjusting only a formulation must preserve manual swaps, even without locks.
        proposed = layout if spec.keys() <= {"mix", "autoAddition", "volume", "addition"} else None
    draft = design.check_shape(draft)
    roster = design.generate(current["experiment_id"],draft)
    if roster["errors"]:
        raise ValueError("；".join(roster["errors"]))
    if roster["plates"] > 512:
        raise ValueError("单次预览最多支持 512 块板，请分批规划。")
    if not proposed:
        mode = spec.get("mode",layout["mode"] if layout else "balanced")
        if mode not in ("random","balanced","sequential"):
            raise ValueError
        if layout and layout["locked"]:
            if old["plate"] != draft["plate"] or roster["samples"] != current["roster"]["samples"] or (
                    len(layout["wells"]) != roster["plates"]*int(draft["plate"])):
                raise ValueError("已有锁孔且样本或容量改变，请先核实并解锁。")
        proposed = plates.arrange(draft,roster,mode,layout if layout and layout["locked"] else None)
    elif layout and layout["locked"] and proposed != layout:
        raise ValueError("当前有锁孔，请核实并解锁后复用模板。")
    if layout and layout != proposed:
        notes.append("将替换当前未锁定的位置，包括手工调整。可撤销本次应用。")
    report = mix.calculate(dict(current,design=draft,roster=roster,layout=proposed),"events",1)
    notes.extend(report.get("warnings", []))
    if not layout:
        notes.append("旧板图已失效，确认应用会重新排板并清除旧锁孔。")
    quality = report.get("quality",{})
    result = dict(design=draft, roster=roster, layout=proposed, notes=list(dict.fromkeys(notes)),
                  issues=report.get("errors",[]), quality=quality)
    result["digest"] = audit.fingerprint([current["id"],current["revision"],proposal,result],False)
    return result
