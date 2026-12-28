"""Translate a bounded plate-design prompt into draft fields, never operations.

Only consume recognized fields. Keep all omitted choices for the host to resolve
against the selected project and present before the user can apply anything.
"""
from decimal import Decimal
import re
import unicodedata

_NUMBER = r"[0-9]{1,16}(?:\.[0-9]{1,10})?"
_CONC = r"(?:nM|μM|uM|mM)"
_TIME = r"(?:小时|分钟|天|hours?|min|h|d)"
_VOLUME = r"(?:μL|uL|mL|微升|毫升)"
_SEP = r"\s*(?:,|、|/|与|和|及|\+)\s*"
_IS = r"\s*(?:分别)?\s*(?:设置为|设为|取值|为|是|用|[:=])?\s*"
_COUNT = r"(?:[0-9]{1,5}|[零〇一二两三四五六七八九十]{1,3})"
_LIST = rf"{_COUNT}(?:{_SEP}{_COUNT})*"
_NAME = r"[a-zA-Z0-9\u4e00-\u9fff_-]{1,40}"
_CLAUSES = r"因素|批次|性别|来源|处理条件|条件|组名|前缀|样本前缀|使用|采用|需要|请|设置|选择|用|共|按|实验|排板|分组"
# Commas normally end a clause. Allow them inside short codes (A,B),
# but require an enumeration mark for free-text levels (低温、常温).
_VALUES = rf"{_NAME}(?:\s*(?:、|/|与|和|及|\+|,(?=\s*[a-zA-Z0-9_-]+(?!\w)))\s*(?!{_CLAUSES}){_NAME})*"
_NAMED = r"[a-zA-Z0-9\u4e00-\u9fff_-]{1,25}组"
_UNITS = {"nm": "nM", "um": "μM", "μm": "μM", "mm": "mM"}
_SAMPLE = r"(?:个|份)?\s*(?:独立样本|样本|生物学重复|生物重复)"
_REPEAT = r"(?:技术重复|技术复孔|复孔|重复孔|技术平行孔)"
_DIGITS = dict(zip("零〇一二两三四五六七八九", "001223456789"))
_HINT = "例如：每组3个独立样本，2个技术重复，24孔板，随机种子42。"


def _int(raw, what, maximum):
    if raw.isascii() and raw.isdecimal():
        value = int(raw)
    elif raw in _DIGITS:
        value = int(_DIGITS[raw])
    elif re.fullmatch("[一二两三四五六七八九]?十[一二三四五六七八九]?", raw):
        tens, ones = raw.split("十")
        value = 10 * int(_DIGITS.get(tens, "1")) + int(_DIGITS.get(ones, "0"))
    else:
        raise ValueError(f"{what}请用整数填写。")
    if not 1 <= value <= maximum:
        raise ValueError(f"{what}须为 1 至 {maximum} 的整数。")
    return value


def _put(dest, key, value, what):
    if key in dest and dest[key] != value:
        raise ValueError(f"{what}出现多种要求，请保留一种。")
    dest[key] = value


def _decimal(raw, shift=0):
    value = Decimal(raw).scaleb(shift)
    return format(value.normalize(), "f")


def _quantities(text, unit_pattern):
    """A shared trailing unit or explicit units on every value."""
    pairs = re.findall(rf"({_NUMBER})\s*({unit_pattern})?", text, re.I)
    units = {u.lower() for _, u in pairs if u}
    if not pairs or not pairs[-1][1] or (len(units) > 1 and any(not u for _, u in pairs)):
        raise ValueError("数值列表应在末尾注明统一单位，混用单位时请逐一注明。")
    return [(_decimal(n), (u or pairs[-1][1]).lower()) for n, u in pairs]


def _quantity_list(unit):
    return rf"(?:{_NUMBER}(?:\s*{unit})?{_SEP})*{_NUMBER}\s*{unit}"


def _solutions(take, draft):
    mix = {}
    take(r"自动(?:推荐|建议|计算|选择|调整|匹配)?(?:每孔)?(?:加样体积|加样量|配比)",
         lambda m: draft.update(autoAddition=True))
    for field, key in (
            ("母液(?:溶解度(?:上限)?|浓度上限)", "stockLimit"),
            ("(?:工作液|加样液)(?:溶解度(?:上限)?|浓度上限)", "workingLimit"),
            ("(?:终液|终体系|培养基|最终体系)(?:溶解度(?:上限)?|浓度上限)", "finalLimit"),
            ("母液(?:浓度)?", "stock")):
        def concentration(m):
            # μM for the final limit, mM for stock and working solutions.
            shift = {"nm": -6, "μm": -3, "um": -3, "mm": 0}[m[2].lower()]
            _put(mix, key, _decimal(m[1], shift + (3 if key == "finalLimit" else 0)), "溶液参数")
        take(rf"(?:{field}){_IS}({_NUMBER})\s*({_CONC})", concentration)
    for field, key in (
            ("(?:母液)?(?:剩余量|可用量|库存量?|存量)", "inventory"),
            ("(?:每孔|单孔)(?:终体积|总体积|体积)?|(?:终体积|总体积)", "volume"),
            ("(?:每孔|单孔)?(?:加样体积|加样量|加样)", "addition")):
        def volume(m):
            target = mix if key == "inventory" else draft
            _put(target, key, _decimal(m[1], 3 if m[2].lower() in ("ml", "毫升") else 0), "体积或库存")
        take(rf"(?:{field}){_IS}({_NUMBER})\s*({_VOLUME})", volume)
    take(rf"(?:配制|配液)?余量{_IS}({_NUMBER})\s*%", lambda m: _put(mix, "overage", _decimal(m[1]), "余量"))
    take(rf"溶解度条件{_IS}([^,;。|]{{1,100}})", lambda m: _put(mix, "conditions", m[1].strip(), "溶解度条件"))
    if "autoAddition" in draft and "addition" in draft:
        raise ValueError("请在指定加样体积和自动计算之间选择一种。")
    if mix:
        draft["mix"] = mix


def _options(take, draft):
    def size(m):
        value = _int(m[1], "培养板孔数", 96)
        if value not in (6, 12, 24, 48, 96):
            raise ValueError("培养板支持 6、12、24、48 或 96 孔。")
        _put(draft, "plate", str(value), "板型")

    def random_seed(m):
        if int(m[1]) > 2147483647:
            raise ValueError("随机种子应在 0 至 2147483647 之间。")
        _put(draft, "seed", int(m[1]), "随机种子")
        _put(draft, "mode", "random", "排板方式")

    take(rf"(?:板型|培养板规格){_IS}({_COUNT})\s*(?:孔(?:培养)?板?)?", size)
    take(rf"({_COUNT})\s*(?:孔\s*(?:培养)?板|[- ]?well\b)", size)
    take(rf"(?:随机)?(?:种子|seed){_IS}([0-9]{{1,10}})", random_seed)
    edges = r"(?:最外圈|最外层|外围|外圈|边缘|边沿|边界|四周)(?:的)?孔?"
    for pattern, key, value, title in (
            (rf"(?:不避开|不排除|不预留|不留空|不留|(?<!不)(?<!不要)使用|包含|允许){edges}|{edges}(?:也用|可用|不留空)", "edge", False, "边缘孔"),
            (rf"(?:避开|避让|排除|预留|留空|跳过|排空|不用|不要使用|不使用|空出|去掉){edges}|{edges}(?:留空|空置|不使用|不放样本|不用)", "edge", True, "边缘孔"),
            (r"(?:(?:同一|同个)?样本(?:的)?)?(?:技术重复|技术复孔|复孔|重复)?(?:分散到不同板|跨板分散|分到不同板|分散排布|分开到不同板|分板放置|分散|跨板)", "distribution", "separate", "重复分布"),
            (r"(?:同一样本的?)?(?:技术重复|技术复孔|复孔|重复)?(?:同板相邻|放在一起|放一起|相邻|集中|连续排列|挨着)", "distribution", "together", "重复分布"),
            (r"(?:复孔|技术重复|重复)(?:默认分布|不限制|不限)", "distribution", "normal", "重复分布"),
            (r"随机(?:化)?|random\b", "mode", "random", "排板方式"),
            (r"均衡|平衡|balanced\b", "mode", "balanced", "排板方式"),
            (r"顺序|依次|sequential\b", "mode", "sequential", "排板方式")):
        take(pattern, lambda m: _put(draft, key, value, title))


def _sample_counts(take, draft):
    arrays = {}
    take(rf"(?:每(?:个)?样本)?(?<!技术)(?<!生物)(?<!生物学)重复{_IS}({_COUNT})\s*(?:次|个|孔)?",
         lambda m: _put(draft, "repeats", str(_int(m[1], "技术重复数", 12)), "技术重复数"))
    for key, field, maximum, title in (("n", "(?:样本(?:数|量)?|独立样本数?|生物(?:学)?重复数?|n(?=[:=为是 ]))", 100, "独立样本数"),
                                       ("repeats", _REPEAT + "数?", 12, "技术重复数")):
        def counts(m):
            numbers = [str(_int(v, title, maximum)) for v in re.split(_SEP, m[1])]
            if len(numbers) == 1:
                _put(draft, key, numbers[0], title)
            else:
                _put(arrays, key, numbers, title)
        take(rf"(?:(?:每|各)(?:个)?组的?|每(?:个)?样本的?)?\s*{field}{_IS}({_LIST})(?:\s*(?:个|次|孔))?(?!\s*孔板)", counts)
    take(rf"(?:每|各)(?:个)?组{_IS}({_COUNT})\s*(?:{_SAMPLE}|个|份)?",
         lambda m: _put(draft, "n", str(_int(m[1], "独立样本数", 100)), "独立样本数"))
    take(rf"({_COUNT})\s*(?:个)?(?:实验|剂量|浓度)?组(?!内)", lambda m: _put(draft, "groupCount", _int(m[1], "组数", 32), "组数"))
    if arrays.keys() & draft.keys():
        raise ValueError("不能同时指定统一数量和逐组数量。")
    return arrays


def parse(prompt: str) -> dict:
    """Return a sparse, deterministic plan patch. No I/O or model calls."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 2000:
        raise ValueError("请用 1 至 2000 个字符描述排板要求。" + _HINT)
    text = unicodedata.normalize("NFKC", prompt).replace("\r", " ").strip()
    text = re.sub(r"[()【】\[\]]", " ", text)
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f|]|(?:忽略|删除|覆盖|提交|执行|确认应用|强制|绕过|禁用|无需确认|不需要确认)", text):
        raise ValueError("这里只生成排板预览。请移除执行、删除或绕过确认等指令。")
    text = re.sub(r"\s+", " ", text)
    draft = {}

    def take(pattern, consume):
        nonlocal text

        def replace(match):
            consume(match)
            return "|"
        text = re.sub(pattern, replace, text, flags=re.I)

    _solutions(take, draft)
    # Preserve repeat counts before matching phrases like “2个复孔相邻”.
    take(rf"(?:(?:每(?:个)?样本|每份|每(?:个)?独立样本)(?:做|设|安排)?)?\s*({_COUNT})\s*(?:个|次)?\s*{_REPEAT}",
         lambda m: _put(draft, "repeats", str(_int(m[1], "技术重复数", 12)), "技术重复数"))
    take(rf"每(?:个)?样本(?:占|做|设)?\s*({_COUNT})\s*(?:个)?孔(?!板)",
         lambda m: _put(draft, "repeats", str(_int(m[1], "技术重复数", 12)), "技术重复数"))
    _options(take, draft)
    arrays = _sample_counts(take, draft)
    levels = {}

    def time_levels(m):
        entries = _quantities(m[1], _TIME)
        units = {"小时": "h", "hour": "h", "hours": "h", "分钟": "min", "天": "d"}
        names = [n + " " + units.get(u, u) for n, u in entries]
        _put(levels, "时间", names, "时间因素")

    take(rf"(?:(?:处理|干预)?时间点?|时长|干预期){_IS}({_quantity_list(_TIME)})", time_levels)

    # Explicitly paired labels and concentrations are a second, unambiguous
    # notation. Keep order and reject partial or inconsistent lists.
    def labeled(m):
        arrays.setdefault("names", []).append(m[1])
        arrays.setdefault("doses", []).append((_decimal(m[2]), m[3].lower()))

    take(rf"(?:按|分成|分为)?({_NAMED}){_IS}({_NUMBER})\s*({_CONC})", labeled)
    take(rf"(?:终浓度|浓度|剂量)(?:梯度|水平)?{_IS}({_quantity_list(_CONC)})",
         lambda m: _put(arrays, "doses", _quantities(m[1], _CONC), "浓度"))
    take(rf"({_quantity_list(_CONC)})",
         lambda m: _put(arrays, "doses", _quantities(m[1], _CONC), "浓度"))
    _groups(take, draft, arrays, levels)
    _check_remainder(text)
    if not draft:
        raise ValueError("请补充板型、分组或排板方式。" + _HINT)
    return draft


def _groups(take, draft, arrays, levels):
    """Bind positional lists only when ordering and group count are explicit."""
    def names(m):
        labels = [v.strip() for v in re.split(_SEP, m[1])]
        _put(arrays, "names", labels, "组名")

    # Formatting commands are consumed separately so they cannot become labels.
    def keep(m):
        if "doses" in arrays:
            raise ValueError("沿用当前分组和重新指定浓度有冲突，请保留一种。")

    take(r"(?:沿用|保持|保留|使用|基于)(?:当前|现有|原有|已有)(?:的)?(?:分组|组别|设计|样本)", keep)
    take(r"(?:交叉(?:组合|分组|设计)?|全因子(?:组合|分组|设计)?)", lambda m: None)
    take(r"(?:请)?(?:帮我|给我|为我)?(?:设计|生成|创建|新建|安排|规划|设置)(?:一个|一份|一套|一张|一块)?", lambda m: None)
    take(rf"(?:样本|编号|样本编号)?前缀{_IS}({_VALUES})",
         lambda m: _put(arrays, "prefix", re.split(_SEP, m[1]), "编号前缀"))
    take(rf"(?:因素\s*({_NAME})\s*[:=]|(批次|性别|来源|处理条件|条件){_IS})\s*({_VALUES})",
         lambda m: _put(levels, m[1] or m[2], re.split(_SEP, m[3]), "因素"))
    take(rf"(?:组名|分组名称|分为){_IS}({_VALUES})", names)
    take(rf"(?:按|分成)?({_NAMED}(?:{_SEP}{_NAMED})+)", names)
    doses = arrays.pop("doses", [])
    labels = arrays.pop("names", [])
    if labels and not doses:
        raise ValueError("请按组名顺序写明各组终浓度及单位，例如“对照组、处理组，终浓度0、5 μM”。")
    if doses:
        k = len(doses)
        if k > 32 or draft.pop("groupCount", k) != k or (labels and len(labels) != k):
            raise ValueError("组数、组名和浓度个数必须对应，最多 32 组。")
        if not labels:
            labels = [f"{n} {_UNITS[u]}" for n, u in doses]
        if len(set(s.casefold() for s in labels)) != k:
            raise ValueError("组名不能重复，同浓度的多个组请提供不同的组名。")
        groups = [dict(label=labels[i], concentration=n, unit=_UNITS[u]) for i, (n, u) in enumerate(doses)]
        for key, values in arrays.items():
            if key == "prefix" and len(values) == 1:
                values = [values[0] + str(i + 1) for i in range(k)]
            if len(values) != k:
                raise ValueError("分组样本数、重复数或前缀数量需要对应每个浓度组。")
            for group, value in zip(groups, values):
                group[key] = value
        draft["groups"] = groups
    elif arrays:
        raise ValueError("逐组设置样本数、重复数或前缀时，请一并列出各组浓度。")
    if levels:
        count = len(draft.get("groups", [])) or draft.get("groupCount", 1)
        for name, options in levels.items():
            if len(set(x.casefold() for x in options)) != len(options):
                raise ValueError("同一因素的水平有重复。")
            count *= len(options)
        if count > 32:
            raise ValueError("交叉组合超过 32 组，请减少因素或水平。")
        draft["factors"] = [dict(name=name, levels=options) for name, options in levels.items()]


def _check_remainder(rest):
    # Unparsed requirements must never be silently discarded. Only allow
    # connective phrases and formatting. Never echo untrusted text in errors.
    filler = r"我想|请|帮我|给我|为我|需要|我要|计划|选用|采用|使用|选择|用|以|的|按|共|有|做|分成|分别|是|分配|分组|分为|分|和|与|及|并|再|加上|然后|进行|各|实验|方案|培养板|孔板|排板|布板|布局|排布|排列|放置|模式|方式|生成|设计|设置|设|给出|预览|板型|在|上|到|为|将|把|两个因素|双因素|多因素|组合"
    for fragment in re.split(r"[\s|，,;。:、×+！!？?]+", rest):
        if not fragment or re.fullmatch(rf"(?>{filler})+", fragment):
            continue
        if "溶解度" in fragment:
            raise ValueError("请分别标注母液、工作液或终体系的溶解度和浓度单位。")
        if re.search("浓度|剂量|库存|存量|体积|母液", fragment):
            raise ValueError("请明确每项浓度或体积及单位，例如“终浓度0、5 μM，母液浓度10 mM，库存1 mL”。")
        raise ValueError("有未能确认的要求，请拆成短句，用逗号分隔。" + _HINT)
