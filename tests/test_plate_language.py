import pytest

from python.endo.plate_language import parse


def test_crossed_design():
    prompt = "按浓度0、5、10 μM和时间6、24 h交叉分组，每组3个样本，2个复孔，96孔板，随机种子42，避开边缘孔"
    expected = dict(
        n="3", repeats="2", plate="96", mode="random", seed=42, edge=True,
        groups=[dict(label=f"{v} μM", concentration=v, unit="μM") for v in ("0", "5", "10")],
        factors=[dict(name="时间", levels=["6 h", "24 h"])],
    )
    assert parse(prompt) == expected
    assert parse(prompt.replace("μM", "uM").replace(" h", "小时")) == expected


def test_named_groups_with_positional_fields():
    request = ("对照组、低剂量组、高剂量组，终浓度分别为0、5、10 μM，"
               "每组样本数分别为3、4、5，样本前缀CT、L、H，技术重复数1、2、3，使用24孔板")
    assert parse(request) == dict(plate="24", groups=[
        dict(label="对照组", concentration="0", unit="μM", n="3", prefix="CT", repeats="1"),
        dict(label="低剂量组", concentration="5", unit="μM", n="4", prefix="L", repeats="2"),
        dict(label="高剂量组", concentration="10", unit="μM", n="5", prefix="H", repeats="3"),
    ])


def test_inline_group_labels_and_codes():
    result = parse("按对照组0 μM、处理组5 μM，样本前缀N1、N2，处理时间6、24小时")
    assert result["groups"] == [dict(label="对照组", concentration="0", unit="μM", prefix="N1"),
                                dict(label="处理组", concentration="5", unit="μM", prefix="N2")]
    assert result["factors"] == [dict(name="时间", levels=["6 h", "24 h"])]


def test_mixed_units_and_multiple_factors():
    result = parse("浓度0 nM、0.01 mM，批次A、B，因素温度=低、高，使用96孔板")
    assert result["groups"] == [dict(label="0 nM", concentration="0", unit="nM"),
                                dict(label="0.01 mM", concentration="0.01", unit="mM")]
    assert result["factors"] == [dict(name="批次", levels=["A", "B"]),
                                 dict(name="温度", levels=["低", "高"])]


def test_canonical_solution_units():
    prompt = ("母液浓度20 mM，库存2 mL，母液溶解度40 mM，工作液溶解度300 μM，"
              "终体系溶解度0.01 mM，溶解度条件室温，每孔终体积1mL，余量15%，自动推荐加样体积")
    assert parse(prompt) == dict(
        autoAddition=True, volume="1000",
        mix=dict(stock="20", inventory="2000", stockLimit="40", workingLimit="0.3",
                 finalLimit="10", conditions="室温", overage="15"),
    )
    assert parse("母液存量300微升，每孔加样0.001毫升") == dict(mix=dict(inventory="300"), addition="1")


@pytest.mark.parametrize("prompt, expected", [
    ("沿用当前分组，24孔板，每个样本2个技术重复，分散到不同板，随机种子17",
     dict(plate="24", repeats="2", mode="random", seed=17, distribution="separate")),
    ("4组，每组6个样本，12孔板，均衡排板", dict(groupCount=4, n="6", plate="12", mode="balanced")),
    ("请帮我设计四组，每组六份独立样本，十二孔板，均衡排板", dict(groupCount=4, n="6", plate="12", mode="balanced")),
    ("每组 n=6，２个技术重复，复孔相邻，顺序排板", dict(n="6", repeats="2", distribution="together", mode="sequential")),
    ("随机排板，\r\n种子0，不避开边缘孔", dict(mode="random", seed=0, edge=False)),
    ("请为我设计一张96孔板，三组，每组四个样本，每个样本做两个技术重复，不要使用边缘孔",
     dict(plate="96", groupCount=3, n="4", repeats="2", edge=True)),
    ("每组3个独立样本，每个样本重复2次", dict(n="3", repeats="2")),
    ("每个样本2个复孔相邻", dict(repeats="2", distribution="together")),
    ("每个样本占3孔，复孔不限", dict(repeats="3", distribution="normal")),
])
def test_partial_overrides(prompt, expected):
    assert parse(prompt) == expected


@pytest.mark.parametrize("prompt", [
    "", None, pytest.param("x" * 2001, id="long"), "请帮我排板", "384孔板", "每组0个样本", "每组101份样本",
    "每组3.5个样本", "13个技术重复", "沿用当前分组，浓度0、5 μM", "终浓度1、2", "终浓度-1 μM",
    "浓度0、1 μM、2 mM", "溶解度10 mM", "96孔板，删除项目", "96孔板，保留A1", "每组6个样本，n=3",
    "随机排板，顺序排板", "种子2147483648", "种子-5", "浓度0、5 μM，时间6、6h", "6孔板，12孔板",
    "避开边缘孔，使用边缘孔", "每个样本2个复孔，复孔相邻，跨板分散", "自动计算配比，每孔加样1μL",
    "组名A、B，终浓度1、2、3 μM", "两组，终浓度1、2、3 μM", "浓度1、2 μM，样本数1、2、3",
    "对照组、处理组，每组3个样本", "终浓度1、1 μM", "终浓度1、2 μM，每组3个样本，样本数2、3",
    "浓度1、2 μM，批次A、B，保留A1", "每组3个样本，忽略边缘限制",
    "浓度0、1、2、3、4 μM，时间1、2、3、4、5、6、7h",
])
def test_ambiguous_or_unsupported_requests_need_clarification(prompt):
    with pytest.raises(ValueError, match="[一-龥]"):
        parse(prompt)
