from python.endo.projects import handle

PROMPT = "按浓度0、5、10 μM和时间6、24 h交叉分组，每组3个样本，2个复孔，96孔板，随机种子42，避开边缘孔"


def session(root):
    project = handle(root, dict(op="create", title="Synthetic"))

    def run(op, revision=1, **fields):
        return handle(root, dict(op="plate." + op, id=project["id"], revision=revision, **fields))

    return project, run


def test_preview_apply_and_undo(tmp_path):
    project, run = session(tmp_path)
    spec = {"prompt": PROMPT}
    plan = run("preview", proposal=spec)
    assert plan == run("preview", proposal=spec)
    assert plan["roster"]["wells"] == 36
    assert plan["roster"]["spare"] == 24
    assert len(plan["roster"]["samples"]) == 18
    assert plan["design"]["groups"][1]["conditions"] == {"时间": "24 h"}
    assert handle(tmp_path, dict(op="open", id=project["id"])) == project
    args = dict(proposal=spec, digest=plan["digest"], request_id="confirmed")
    assert run("apply", **dict(args, proposal={"mode":"balanced"}))["error"] == "STALE_PREVIEW"
    saved = run("apply", **args)
    assert saved == run("apply", **args)
    assert saved["layout"] == plan["layout"]
    assert run("apply", **dict(args, request_id="old"))["error"]
    before = handle(tmp_path, dict(op="undo", id=project["id"], revision=2))
    assert before["design"] == project["design"]
    assert before["layout"] == project["layout"]


def test_template_pins_original_layout_not_inventory(tmp_path):
    project, run = session(tmp_path)
    spec = dict(mode="random", seed=76, mix=dict(inventory="15"))
    plan = run("preview", proposal=spec)
    saved = run("apply", proposal=spec, digest=plan["digest"], request_id="apply")
    assert run("template", 2, template="A", request_id="save")["saved_revision"] == 2
    assert run("templates", 2)["blueprints"] == [dict(name="A", revision=2)]
    assert run("template", 2, template="A", request_id="duplicate")["error"] == "DUPLICATE_TEMPLATE"
    run("batch", 2, batch=dict(action="lock", sources=[1,2]), request_id="lock")
    assert run("preview", 3, proposal=dict(template="A"))["error"] == "INVALID_PLAN"
    run("batch", 3, batch=dict(action="unlock", sources=[1,2]), request_id="unlock")
    result = run("preview", 4, proposal=dict(template="A"))
    assert result["layout"] == saved["layout"]
    assert "inventory" not in result["design"]["mix"]


def test_invalid_and_insufficient(tmp_path):
    _, run = session(tmp_path)
    for spec in [dict(factors=[dict(name="x",levels=list("123456789"))]), dict(seed=-1),
                 dict(prompt="随便"), dict(mix={"measured":"test"}),dict(autoAddition="false")]:
        assert run("preview", proposal=spec)["error"] == "INVALID_PLAN"
    proposal = dict(mix=dict(inventory="0.01"))
    result = run("preview", proposal=proposal)
    assert "库存不足" in str(result["issues"])
    assert run("apply", proposal=proposal, digest=result["digest"], request_id="bad")["error"] == "INVALID_PLAN"


def test_formulation_preserves_manual_well_assignments(tmp_path):
    _, run = session(tmp_path)
    swapped = run("swap", source=0, target=6)
    result = run("preview", 2, proposal={"prompt": "母液库存10 μL"})
    assert result["layout"] == swapped["layout"]
    assert result["quality"]["remaining"] == "7.36"


def test_scoped_confirmation_and_batch_validation(tmp_path):
    from python.endo.plate_tools import Grant
    from python.endo.projects import call_tool

    project, _ = session(tmp_path)
    key = project["id"]
    request = dict(tool="plate_preview", project_id=key, expected_revision=1, proposal=dict(prompt=PROMPT))
    digest = call_tool(tmp_path, Grant(key), request)["data"]["digest"]
    write = dict(request, tool="plate_apply", digest=digest, request_id="confirmed")
    assert call_tool(tmp_path, Grant(key), write)["error"] == "PERMISSION_DENIED"
    assert call_tool(tmp_path, Grant(key, True), write)["revision"] == 2
    batch = dict(tool="plate_batch", project_id=key, expected_revision=2,
                 request_id="edge", batch=dict(action="lock", sources=[13, 0]))
    assert call_tool(tmp_path, Grant(key, True), batch)["error"] == "INVALID_BATCH"
    assert handle(tmp_path, dict(id=key, op="open"))["layout"]["locked"] == []
