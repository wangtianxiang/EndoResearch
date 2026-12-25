"""Two-sided inference on biological units, never on individual wells."""
from collections import defaultdict
import math
from statistics import mean, variance

import scipy
from scipy import stats

from .plate_tools import error


def compare(run, method):
    control = run["options"]["control"]
    groups = defaultdict(list)
    points = run["points"]
    for p in points:
        groups[p["group"]].append(p)
    labels = [control] + [k for k in groups if k != control]
    arrays = [[p["delta"] for p in groups[k]] for k in labels]
    invalid = error("DESIGN_REQUIRED", "method", "请核对独立样本量、配对、批次、方差和检验方法。")
    if (len(arrays) < 2 or min(map(len, arrays)) < 2 or len({p["batch"] for p in points}) > 1
            or method != "paired" and any(p["pair"] for p in points)):
        return invalid
    result = dict(method=method, run_id=run["run_id"], scale="deltaCt", control=control,
                  scipy=scipy.__version__, comparisons=[])
    if method == "dunnett" and 3 <= len(arrays) <= 16:
        if not any(variance(a) for a in arrays):
            return invalid
        test = stats.f_oneway(*arrays)
        result.update(anova_p=float(test.pvalue), correction="Dunnett")
        post = stats.dunnett(*arrays[1:], control=arrays[0], rng=42)
        ci = post.confidence_interval(confidence_level=.95)
        for i, group in enumerate(labels[1:]):
            result["comparisons"].append(dict(group=group, effect=mean(arrays[i+1])-mean(arrays[0]),
                                              p=float(post.pvalue[i]), low=float(ci.low[i]), high=float(ci.high[i])))
    elif len(arrays) == 2 and method in ("welch", "paired"):
        a, b = arrays
        if method == "paired":
            pairs = [{p["pair"]: p["delta"] for p in groups[k]} for k in labels]
            if (not all(pairs[0]) or pairs[0].keys() != pairs[1].keys()
                    or len(pairs[0]) != len(a) or len(pairs[1]) != len(b)):
                return invalid
            b = [pairs[1][key] for key in pairs[0]]
            if not variance([y-x for x, y in zip(a, b)]):
                return invalid
            test = stats.ttest_rel(b, a)
        else:
            if not variance(a) + variance(b):
                return invalid
            test = stats.ttest_ind(b, a, equal_var=False)
        ci = test.confidence_interval()
        result["comparisons"].append(dict(group=labels[1], effect=mean(b)-mean(a), p=float(test.pvalue),
                                          low=float(ci.low), high=float(ci.high)))
    else:
        return invalid
    if not all(math.isfinite(row[key]) for row in result["comparisons"] for key in ("p", "low", "high")):
        return invalid
    return result
