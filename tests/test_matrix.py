import base64
import hashlib
import io

import pytest
from openpyxl import Workbook

from python.endo import matrix


def upload(text):
    return dict(format="csv", content=base64.b64encode(text.encode()).decode())


def workbook(body):
    book = Workbook()
    book.active.title = "说明"
    book.active.append(["合成数据"])
    ws = book.create_sheet("定量")
    for row in body:
        ws.append(row)
    stream = io.BytesIO()
    book.save(stream)
    return dict(format="xlsx", content=base64.b64encode(stream.getvalue()).decode())


WIDE = dict(layout="features", header=1, group=2, id=1, first=2)
SAMPLES = dict(layout="samples", header=1, group=2, id=1, first=3)
LONG = dict(layout="long", header=1, group=2, id=1, feature=3, value=4)


@pytest.mark.parametrize("text,rules", [
    ("ID,S1,S2\nGroup,A,B\nM1,0,1.5\nM2,NA,2", WIDE),
    ("ID,group,M1,M2\nS1,A,0,\nS2,B,1.5,2", SAMPLES),
    ("ID,group,name,value\nS1,A,M1,0\nS2,B,M1,1.5\nS2,B,M2,2", LONG),
])
def test_layouts_preserve_identity_and_missing(text, rules):
    parsed = matrix.parse(upload(text), rules)
    assert parsed["features"] == ["M1", "M2"]
    assert parsed["samples"] == ["S1", "S2"]
    assert parsed["groups"] == ["A", "B"]
    assert parsed["values"] == [[0, 1.5], [None, 2]]
    assert parsed["sha256"] == hashlib.sha256(text.encode()).hexdigest()


def test_excel_offset_sheet_and_template_reuse():
    file = workbook([["导出"], [], ["分组", "", "QC", "A"], ["名称", "注释", "S1", "S2"],
                     ["X", "test", "Not detected", 0.25]])
    assert matrix.inspect_file(file) == dict(sheets=["说明", "定量"], rows=[["合成数据"]])
    assert matrix.inspect_file(file, "定量")["rows"][1] == []
    rules = dict(WIDE, sheet="定量", header=4, group=3, first=3, missing="not detected,ND")
    result = matrix.parse(file, rules)
    assert result["values"] == [[None, 0.25]]
    assert result["groups"] == ["QC", "A"]
    template = dict(rules, signature=result["signature"])
    updated = workbook([["导出"], [], ["分组", "", "A", "B"], ["名称", "注释", "S3", "S4"],
                        ["Y", "test", 1, 2]])
    assert matrix.parse(updated, template)["samples"] == ["S3", "S4"]
    changed = workbook([["导出"], [], ["分组", "", "A", "B"], ["注释", "名称", "S3", "S4"],
                        ["test", "Y", 1, 2]])
    with pytest.raises(ValueError, match="模板"):
        matrix.parse(changed, template)
    with pytest.raises(ValueError, match="工作表"):
        matrix.parse(file, dict(rules, sheet="不存在"))


def test_manual_assignments_are_required_for_each_new_file():
    rules = dict(WIDE, group=0, groups=["QC", "A"])
    result = matrix.parse(upload("ID,S1,S2\nX,1,2"), rules)
    assert result["groups"] == ["QC", "A"]
    template = dict(WIDE, group=0, signature=result["signature"])
    new = upload("ID,S2,S1\nX,1,2")
    with pytest.raises(ValueError, match="组名"):
        matrix.parse(new, template)
    assert matrix.parse(new, dict(template, groups=["A", "QC"]))["groups"] == ["A", "QC"]
    with pytest.raises(ValueError, match="组名"):
        matrix.parse(upload("ID,S2,S1\nX,1,2"), dict(rules, groups=["QC"]))


@pytest.mark.parametrize("text,rules,reason", [
    ("ID,S,S\nGroup,A,B\nX,0,1", WIDE, "重复"),
    ("ID,S,T\nGroup,A,B\nX,0,1\nX,0,2", WIDE, "重复"),
    ("ID,S,T\nGroup,A,B\nX,0,1e999", WIDE, "第 3 行第 3 列"),
    ("ID,S,T\nGroup,A,B\nX,0,1,2", WIDE, "超出"),
    ("ID,S,T\nGroup,A,B\nX,0,1", dict(WIDE, header=True), "范围"),
    ("ID,S,T\nGroup,A,B\nX,0,1", dict(WIDE, group=1), "不能相同"),
    ("S,G,M,V\nS1,A,X,1\nS1,A,X,2", LONG, "重复"),
    ("S,G,M,V\nS1,A,X,1\nS1,B,Y,2", LONG, "冲突"),
    ("S,G,M,V\nS1,A,X,1", dict(LONG, value=3), "不同列"),
    ("S,G,M,V\nS1,A,X,1", dict(SAMPLES, first=2), "之前"),
    ("ID,S,T\nGroup,A,B\nX,=2,1", WIDE, "公式"),
])
def test_conflicts_are_not_silently_dropped(text, rules, reason):
    with pytest.raises(ValueError, match=reason):
        matrix.parse(upload(text), rules)


def test_read_limits_and_active_content():
    result = matrix.inspect_file(upload(("x," * 70 + "\n") * 25))
    assert len(result["rows"]) == 15 and len(result["rows"][0]) == 60
    with pytest.raises(ValueError, match="公式"):
        matrix.parse(workbook([["X", "=1+1"]]), dict(WIDE, sheet="定量"))
    with pytest.raises(ValueError, match="无法读取"):
        matrix.inspect_file(dict(format="xlsx", content="bad archive!"))
    with pytest.raises(ValueError, match="1 MiB"):
        matrix.inspect_file(upload("x" * 1048577))
    with pytest.raises(ValueError, match="10 万"):
        matrix.parse(upload("sample,group,feature,value\n" +
                            "".join(f"S{i % 100},A,X{i},1\n" for i in range(1100))), LONG)


@pytest.mark.parametrize("cover", [[], [["=1+1"]]])
def test_invalid_cover_does_not_hide_other_worksheets(cover):
    book = Workbook()
    for row in cover:
        book.active.append(row)
    ws = book.create_sheet("Data")
    for row in [["ID", "S1"], ["group", "A"], ["X", 2]]:
        ws.append(row)
    stream = io.BytesIO()
    book.save(stream)
    file = dict(format="xlsx", content=base64.b64encode(stream.getvalue()).decode())
    preview = matrix.inspect_file(file)
    assert preview["sheets"] == ["Sheet", "Data"] and preview["warning"]
    assert preview["rows"] == []
    with pytest.raises(ValueError):
        matrix.parse(file, WIDE)
    assert matrix.parse(file, dict(WIDE, sheet="Data"))["values"] == [[2]]
