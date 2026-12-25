"""Read user-mapped omics tables. No file paths, formulas or executable templates."""
import base64
import hashlib
import io
import json
import math
import re
from zipfile import ZipFile

from .preview import text_rows


class MappingError(ValueError):
    """Safe, actionable messages for the import wizard."""


def _collect(source):
    rows = []
    cells = 0
    for row in source:
        cells += len(row)
        if len(rows) >= 10000 or len(row) > 2048 or cells > 150000:
            raise MappingError("表格过大，请拆分到 10000 行、2048 列、15 万个单元格以内。")
        if any(len(v) > 256 or "\x00" in v or v.lstrip().startswith("=") for v in row):
            raise MappingError("单元格含公式、无效字符或超过 256 个字符，请检查后另存为纯值表。")
        while row and not row[-1].strip():
            row.pop()
        rows.append(row)
    if not any(rows):
        raise MappingError("当前表格为空，请选择有数据的工作表。")
    return rows


def _excel(raw, sheet, inspect):
    from openpyxl import load_workbook

    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 256 or sum(entry.file_size for entry in entries) > 8 * 1024**2:
            raise MappingError("工作簿解压后过大，请仅保留需要导入的数据表。")
        if any(entry.filename.lower().endswith("vbaproject.bin") for entry in entries):
            raise MappingError("不接受带宏的工作簿，请另存为纯值 XLSX 文件。")
    book = load_workbook(io.BytesIO(raw), read_only=True, keep_links=False)
    names = []
    try:
        names = [ws.title for ws in book.worksheets]
        if sheet and sheet not in names:
            raise MappingError("工作表名称已变化，请重新选择工作表并核对模板。")
        ws = book[sheet or names[0]]
        ws.reset_dimensions()

        def rows():
            for row in ws.rows:
                if any(cell.data_type == "f" for cell in row):
                    raise MappingError("工作表中有公式，请将结果另存为纯值后再导入。")
                yield [str(c.value) if c.value is not None else "" for c in row]

        return names, _collect(rows()), None
    except Exception as exc:
        # A cover sheet can be empty or contain formulas. Keep other sheets
        # selectable without reading values from an invalid worksheet.
        if not inspect or not names:
            raise
        warning = str(exc) if isinstance(exc, MappingError) else "无法读取当前工作表，请更换工作表。"
        return names, [], warning
    finally:
        book.close()


def _read(file, sheet, inspect=False):
    warning = None
    try:
        if (not isinstance(file, dict) or set(file) != {"format", "content"}
                or file["format"] not in ("csv", "xlsx") or not isinstance(sheet, str)
                or not isinstance(file["content"], str) or len(file["content"]) > 1398104):
            raise MappingError("请使用 1 MiB 以内的 UTF-8 CSV 或 XLSX 表格。")
        raw = base64.b64decode(file["content"], validate=True)
        if len(raw) > 1024**2:
            raise MappingError("文件不能超过 1 MiB。")
        if file["format"] == "xlsx":
            names, rows, warning = _excel(raw, sheet, inspect)
        else:
            if sheet not in ("", "CSV"):
                raise MappingError("CSV 文件只有一张表，请重新核对模板。")
            names = ["CSV"]
            rows = _collect(values for _, values in text_rows(raw))
    except MappingError:
        raise
    except Exception:
        # Parser diagnostics may contain untrusted input. Never forward them.
        raise MappingError("无法读取表格，请检查文件格式和编码。") from None
    return hashlib.sha256(raw).hexdigest(), names, rows, warning


def inspect_file(file, sheet=""):
    _, sheets, rows, warning = _read(file, sheet, inspect=True)
    if warning:
        return dict(sheets=sheets, rows=[], warning=warning)
    return dict(sheets=sheets, rows=[row[:60] for row in rows[:15]])


def _label(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 256
            or value.strip()[0] in "=+@-" or any(ord(c) < 32 for c in value)):
        raise MappingError("样本、特征或组名为空或含不安全字符，请检查映射。")
    return value.strip()


def _unique(labels):
    if len(set(labels)) != len(labels):
        raise MappingError("样本或特征名称重复，请核对方向并提供唯一编号。")


def _size(features, samples):
    if not features or not samples:
        raise MappingError("没有可用数据，请检查表头、数据方向和首个数据列。")
    if len(features) > 5000 or len(samples) > 256 or len(features) * len(samples) > 100000:
        raise MappingError("请拆分为不超过 5000 个特征、256 个样本、10 万个测量值的表格。")


def parse(file, mapping):
    """Normalize wide or long data into a feature-by-sample matrix (1-based rules)."""
    if not isinstance(mapping, dict) or mapping.get("layout") not in ("features", "samples", "long"):
        raise MappingError("请选择特征按行、样本按行或长表格式。")
    layout = mapping["layout"]
    sheet = mapping.get("sheet", "")
    digest, sheets, rows, _ = _read(file, sheet)
    missing = mapping.get("missing", "NA,N/A,ND")
    if not isinstance(missing, str) or len(missing) > 256:
        raise MappingError("缺失标记请用英文逗号分隔，总长度不超过 256。")
    tokens = {s.strip().casefold() for s in missing.split(",")} | {""}

    def index(key, limit, minimum=1):
        n = mapping.get(key)
        if type(n) is not int or not minimum <= n <= limit:
            raise MappingError("请检查表头行号、组别位置和列号是否在表格范围内。")
        return n

    header = index("header", len(rows))
    headers = [s.strip() for s in rows[header - 1]]
    width = len(headers)
    identifier = index("id", width)
    group = index("group", len(rows) if layout == "features" else width, 1 if layout == "long" else 0)
    first = index("first", width) if layout != "long" else None
    if layout == "features" and group == header:
        raise MappingError("组别行与样本表头行不能相同。")
    if layout != "features" and group == identifier:
        raise MappingError("样本编号和组别必须使用不同列。")
    if first and (identifier >= first or (layout == "samples" and group >= first)):
        raise MappingError("编号列和组别列需位于首个数据列之前。")
    start = max(header, group) if layout == "features" else header
    data = [(n, row) for n, row in enumerate(rows[start:], start + 1) if row]
    if any(len(row) > width for _, row in data):
        raise MappingError("数据超出表头范围，请核对表头行和末列名称。")

    def text(row, column):
        return row[column - 1].strip() if column <= len(row) else ""

    def number(n, row, column):
        value = text(row, column)
        if value.casefold() in tokens:
            return None
        if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", value):
            result = float(value)
            if math.isfinite(result):
                return result
        raise MappingError(f"第 {n} 行第 {column} 列不是有效数值，请核对数据列和缺失标记。")

    # Templates never retain positional group assignments. Sample IDs may vary.
    structure = [file["format"], sheet or sheets[0], layout, header, identifier, group, first]
    if layout == "long":
        feature = index("feature", width)
        value = index("value", width)
        if len({identifier, group, feature, value}) != 4:
            raise MappingError("长表的样本、组别、特征和数值必须分别指定不同列。")
        structure.extend([headers, feature, value])
        membership, table = {}, {}
        for n, row in data:
            sample = _label(text(row, identifier))
            label = _label(text(row, group))
            name = _label(text(row, feature))
            if membership.setdefault(sample, label) != label:
                raise MappingError(f"第 {n} 行的样本组别与此前记录冲突。")
            record = table.setdefault(name, {})
            if sample in record:
                raise MappingError(f"第 {n} 行重复记录了同一样本和特征，请先复核。")
            record[sample] = number(n, row, value)
        features, samples, groups = list(table), list(membership), list(membership.values())
        _size(features, samples)
        values = [[record.get(s) for s in samples] for record in table.values()]
    else:
        columns = range(first, width + 1)
        horizontal = [_label(headers[c - 1]) for c in columns]
        vertical = [_label(text(row, identifier)) for _, row in data]
        _unique(horizontal)
        _unique(vertical)
        by_feature = layout == "features"
        features, samples = (vertical, horizontal) if by_feature else (horizontal, vertical)
        _size(features, samples)
        structure.append(headers[:first - 1] if by_feature else headers)
        if not group:
            manual = mapping.get("groups")
            if not isinstance(manual, list) or len(manual) != len(samples):
                raise MappingError(f"请按样本顺序填写 {len(samples)} 个组名。")
            groups = [_label(item) for item in manual]
        elif by_feature:
            group_row = rows[group - 1]
            if len(group_row) != width:
                raise MappingError("组别行的末列与样本表头不一致。")
            structure.append(group_row[:first - 1])
            groups = [_label(text(group_row, c)) for c in columns]
        else:
            groups = [_label(text(row, group)) for _, row in data]
        values = [[number(n, row, c) for c in columns] for n, row in data]
        if not by_feature:
            values = [list(row) for row in zip(*values)]

    signature = hashlib.sha256(json.dumps(structure).encode()).hexdigest()
    if mapping.get("signature", "") not in ("", signature):
        raise MappingError("文件结构与模板不一致，请重新核对映射并预览。")
    return dict(features=features, samples=samples, groups=groups, values=values,
                sha256=digest, signature=signature)
