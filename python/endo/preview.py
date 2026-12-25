"""Bounded, read-only previews. Uploaded bytes never become a path."""
import base64
import csv
import hashlib
import io
import re
from zipfile import ZipFile


def spreadsheet(raw):
    from openpyxl import load_workbook

    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 256 or sum(i.file_size for i in entries) > 8 * 1024**2:
            raise ValueError
    book = load_workbook(io.BytesIO(raw), read_only=True, keep_links=False)
    try:
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        for n, row in enumerate(sheet.rows, 1):
            if any(cell.data_type == "f" for cell in row):
                raise ValueError
            yield n, [str(cell.value) if cell.value is not None else "" for cell in row]
    finally:
        book.close()


def text_rows(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    while True:
        line = reader.line_num + 1
        row = next(reader, None)
        if row is None:
            return
        yield line, row


def parse(file):
    if set(file) != {"format", "content"} or file["format"] not in ("csv", "xlsx"):
        raise ValueError
    raw = base64.b64decode(file["content"], validate=True)
    if len(raw) > 1024**2:
        raise ValueError
    source = spreadsheet(raw) if file["format"] == "xlsx" else text_rows(raw)
    rows = []
    try:
        for line, values in source:
            if line > 10001 or len(values) > 64 or any(len(v) > 256 for v in values):
                raise ValueError
            if any(v.strip() for v in values):
                rows.append((line, [v.strip() for v in values]))
    finally:
        source.close()
    if len(rows) < 2:
        raise ValueError
    _, headers = rows.pop(0)
    if (not all(headers) or len(set(headers)) != len(headers)
            or any(len(row) > len(headers) for _, row in rows)):
        raise ValueError
    return hashlib.sha256(raw).hexdigest(), headers, rows


ALIASES = {
    "pair": ("pair", "pair_id"), "batch": ("batch", "batch_id"), "role": ("role", "角色"),
    "sample": ("sample", "sample name", "样本"), "gene": ("gene", "target", "基因"),
    "plate": ("plate", "板号"), "well": ("well", "孔位"), "group": ("group", "组别"),
    "ct": ("ct", "cq", "ct1"), "ct2": ("ct2",),
}


def read(file, mapping, size):
    try:
        digest, headers, rows = parse(file)
    except Exception:
        # Parser exceptions can include raw cell values. Keep them out of IPC.
        return dict(errors=["无法读取文件。请检查格式、唯一表头、公式及文件大小。"])
    if not isinstance(mapping, dict) or mapping.keys() - ALIASES.keys():
        raise ValueError
    if not mapping:
        mapping = {k: h for k, names in ALIASES.items() for h in headers if h.casefold() in names}
    if any(h not in headers for h in mapping.values()):
        raise ValueError
    result = dict(sha256=digest, headers=headers, mapping=mapping, rows=[], errors=[], warnings=[])
    if not {"sample", "gene", "ct"} <= mapping.keys() or len(set(mapping.values())) != len(mapping):
        result["warnings"].append("请分别映射样本、基因、Ct，每一列只能使用一次。")
        return result
    if "ct2" in mapping and "well" in mapping:
        result["warnings"].append("一个孔位只能对应一个 Ct。双列复孔请取消孔位映射。")
        return result
    if "well" not in mapping:
        result["warnings"].append("未映射孔位，无法检查重复孔。")
    seen = {}
    for line, values in rows:
        record = dict(zip(headers, values))

        def field(key):
            return record.get(mapping.get(key), "")

        plate = field("plate") if "plate" in mapping else "1"
        well = field("well").upper()
        match = re.fullmatch("([A-P])0?([1-9]|1[0-9]|2[0-4])", well)
        issues = []
        if not plate or not field("sample") or not field("gene"):
            issues.append("缺少板号、样本或基因")
        if "well" in mapping:
            if not match or (size == "96" and (match[1] > "H" or int(match[2]) > 12)):
                issues.append("孔位无效")
            else:
                well = match[1] + match[2]
                if (plate, well) in seen:
                    issues.append(f"重复孔，与第 {seen[plate, well]} 行冲突")
                else:
                    seen[plate, well] = line
        for key in ("ct", "ct2"):
            if key not in mapping:
                continue
            value = field(key)
            flags = issues.copy()
            if not value:
                flags.append("缺失")
            elif value.casefold() in ("undetermined", "undetected"):
                flags.append("未扩增")
            elif not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
                flags.append("Ct 无效")
            result["rows"].append(dict(line=line, column=mapping[key], plate=plate, well=well,
                                       sample=field("sample"), group=field("group"), gene=field("gene"),
                                       pair=field("pair"), batch=field("batch"),
                                       role=field("role").lower() or "sample", ct=value, issues=flags))
    return result
