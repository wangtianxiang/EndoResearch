"""Project-scoped commands. The host selects one project and grants writes."""
from dataclasses import dataclass

from . import plate_tools
from .plate_tools import error


@dataclass(frozen=True)
class Tool:
    name: str
    op: str
    fields: tuple = ()
    write: bool = False
    versioned: bool = False


TOOLS = {
    "reference_search": Tool("reference.search", "reference.search", ('database', 'query', 'consent'), versioned=True),
    "reference_verify": Tool("reference.verify", "reference.verify", ('identifier', 'consent'), versioned=True),
    "reference_parse": Tool("reference.parse", "reference.parse", ('encoding', 'bibliography'), versioned=True),
    "reference_format": Tool("reference.format", "reference.format", ('encoding', 'records', 'citation_style'), versioned=True),
    "document_catalog": Tool("document.catalog", "document.catalog", (), versioned=True),
    "document_preview": Tool("document.preview", "document.preview", ('selection',), versioned=True),
    "document_create": Tool("document.create", "document.create", ('selection', 'digest'), write=True),
    "document_get": Tool("document.get", "document.get", ('document_id', 'version'), versioned=True),
    "document_check": Tool("document.check", "document.check", ('document_id', 'version'), versioned=True),
    "document_diff": Tool("document.diff", "document.diff", ('document_id', 'version', 'previous'), versioned=True),
    "document_update": Tool("document.update", "document.update", ('document_id', 'version', 'changes'), write=True),
    "document_extract": Tool("document.extract", "document.extract", ('content',), versioned=True),
    "document_export": Tool("document.export", "document.export", ('document_id', 'version'), write=True),
    "omics_inspect": Tool("omics.inspect", "omics.inspect", ('file', 'sheet'), versioned=True),
    "omics_preview": Tool("omics.preview", "omics.preview", ('file', 'rules'), versioned=True),
    "omics_catalog": Tool("omics.catalog", "omics.catalog", (), versioned=True),
    "omics_template": Tool("omics.template", "omics.template", ('file', 'rules', 'template'), write=True),
    "omics_analyze": Tool("omics.analyze", "omics.analyze", ('file', 'rules', 'comparison'), write=True),
    "omics_get": Tool("omics.get", "omics.get", ('run_id',), versioned=True),
    "omics_export": Tool("omics.export", "omics.export", ('run_id',), write=True),
    "figure_preview": Tool("figure.preview", "figure.preview", ('run_id', 'spec'), versioned=True),
    "figure_list": Tool("figure.list", "figure.list", ('run_id',), versioned=True),
    "figure_create": Tool("figure.create", "figure.create", ('run_id', 'spec'), write=True),
    "figure_update": Tool("figure.update", "figure.update", ('run_id', 'spec', 'figure_id', 'version'), write=True),
    "figure_export": Tool("figure.export", "figure.export", ('run_id', 'figure_id', 'version'), write=True),
    "qpcr_qc": Tool("qpcr.qc", "qpcr.qc", ('file', 'mapping'), versioned=True),
    "qpcr_analyze": Tool("qpcr.analyze", "qpcr.analyze", ('file', 'mapping', 'options'), write=True),
    "analysis_list": Tool("analysis.list", "analysis.list", (), versioned=True),
    "analysis_get": Tool("analysis.get", "analysis.get", ('run_id',), versioned=True),
    "stats_run": Tool("stats.run", "stats.run", ('run_id', 'method'), versioned=True),
    "qpcr_plan": Tool("qpcr.plan", "qpcr.plan", ("plate",), versioned=True),
    "qpcr_import": Tool("qpcr.import", "qpcr.import", ("file", "mapping"), versioned=True),
    "project_open": Tool("project.open", "open"),
    "project_get_context": Tool("project.get_context", "open"),
    "project_changes": Tool("project.changes", "project.changes", ("after",)),
    "sample_list": Tool("sample.list", "open"),
    "experiment_update": Tool("experiment.update", "save", ("design",), write=True),
    "plate_preview": Tool("plate.preview", "plate.preview", ("proposal",), versioned=True),
    "plate_apply": Tool("plate.apply", "plate.apply", ("proposal", "digest"), write=True),
    "plate_batch": Tool("plate.batch", "plate.batch", ("batch",), write=True),
    "plate_template": Tool("plate.template", "plate.template", ("template",), write=True),
    "plate_templates": Tool("plate.templates", "plate.templates", (), versioned=True),
    "plate_get": Tool("plate.get", "open", ("object_id",)),
    "plate_move": Tool("plate.move", "plate.swap", ("object_id", "args"), write=True),
    "plate_design": Tool("plate.design", "plate.arrange", ("mode",), write=True),
    "plate_lock": Tool("plate.lock", "plate.lock", ("object_id", "well"), write=True),
    "mix_calculate": Tool("mix.calculate", "mix.calculate", ("scope", "plate"), versioned=True),
    "plate_export": Tool("plate.export", "plate.export", ("plate",), write=True),
    "mix_export": Tool("mix.export", "mix.export", ("scope", "plate"), write=True),
    "raw_index": Tool("raw.index", "index_raw", write=True),
    "history_undo": Tool("history.undo", "undo", write=True),
}


def translate(grant, payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("tool"), str):
        raise ValueError
    tool = TOOLS.get(payload["tool"])
    if not tool:
        return error("UNKNOWN_TOOL", "tool", "Unknown tool")
    if tool.op in ("reference.search","reference.verify") and grant.literature is not True:
        return error("PERMISSION_DENIED", "consent", "Online literature access is disabled")
    if payload.get("project_id") != grant.project_id or (tool.write and grant.writable is not True):
        return error("PERMISSION_DENIED", "project_id", "Project or operation not authorized")
    fields = {"project_id", "tool", *tool.fields}
    request = dict(id=grant.project_id, op=tool.op)
    if tool.write or tool.versioned:
        revision = payload.get("expected_revision")
        if type(revision) is not int or revision < 1:
            raise ValueError
        request["revision"] = revision
        fields.add("expected_revision")
    if tool.write:
        fields.add("request_id")
        request["request_id"] = payload["request_id"]
    if set(payload) != fields:
        raise ValueError
    request.update({key: payload[key] for key in tool.fields})
    if tool.op == "plate.swap":
        args = request["args"]
        if (not isinstance(args, dict) or set(args) - {"target_plate"} != {"mode", "from", "to"}
                or args["mode"] != "swap"):
            raise ValueError
    return request


def view(alias, result, request):
    if "error" in result:
        return result
    if alias in ("plate_get", "plate_move", "plate_lock"):
        return plate_tools.view(result, request)
    revision = result.get("revision", request.get("revision"))
    response = dict(object_id=request["id"], revision=revision, warnings=[], artifact_refs=[])
    if alias in ('plate_preview', 'plate_templates', 'plate_template', 'qpcr_qc', 'qpcr_analyze', 'analysis_list', 'analysis_get', 'stats_run'):
        return dict(response, data=result)
    if alias.startswith(("document_", "omics_", "reference_")) or alias in ('figure_preview', 'figure_list', 'figure_create', 'figure_update', 'figure_export'):
        response["artifact_refs"] = result.get("files", [])
        return dict(response, data=result)
    if alias in ("qpcr_plan", "qpcr_import"):
        if result["errors"]:
            return error(result.get("code", "INVALID_QPCR"), "design" if alias == "qpcr_plan" else "file",
                         "Check qPCR inputs", warnings=result["errors"])
        response["warnings"] = result.get("warnings", [])
        data = {k: v for k, v in result.items() if k not in ("warnings", "errors")}
    elif alias == "sample_list":
        data = result["roster"]
        response["object_id"] = result["experiment_id"]
    elif alias == "project_changes":
        data = dict(events=result["events"], cursor=result["cursor"])
    elif alias in ("mix_calculate", "mix_export", "plate_export"):
        if result["errors"]:
            return error("INVALID_MIX", "design", "Check mix parameters", warnings=result["errors"])
        response["warnings"] = result["warnings"]
        if "filename" in result:
            response["artifact_refs"] = result.get("files", [result["filename"]])
        data = {key: result[key] for key in ("rows", "total", "events", "solvent", "quality") if key in result}
    elif alias == "raw_index":
        data = result
    else:
        data = dict(experiment_id=result["experiment_id"], can_undo=result["can_undo"],
                    plate_count=result["roster"].get("plates", 0), layout_ready=bool(result["layout"]))
        if alias == "project_get_context":
            data["design"] = result["design"]
        response["warnings"] = result["roster"]["errors"]
    return dict(response, data=data)
