"""教学用的模型评测门禁。容量、安全和外部动作权限仍要单独验证。

只改运维参数且指纹没变，才可以免跑这批模型题。其他情况先检查两边的任务是否完整、题目是否配对。
先守住答对率、任务平均用量和执行耗时的底线，再查逐题回归和答错率的配对差值。
旧规则（strict_targets=True）还把长期目标当成了底线。单元二十六在同一批记录上比较两种规则。
"""
import math
import statistics as st
from collections import Counter

FLOORS = {"right_min": 0.80, "tokens_max": 6000, "p90_seconds_max": 60}
TARGETS = {"right_min": 0.85, "wrong_max": 0.10}


def summarize(runs):
    """按提交的任务数统计。未完成另计，不能归入“未推荐”。只有完整的记录才用于门禁比较。"""
    n = len(runs)
    secs = sorted(r["seconds"] for r in runs)
    counts = Counter(r["outcome"] for r in runs if r.get("status", "done") == "done")
    return {"n": n, "right": counts["right"] / n, "wrong": counts["wrong"] / n,
            "unknown": counts["unknown"] / n, "unfinished": n - sum(counts.values()),
            "tokens": st.mean(r["tokens"] for r in runs), "p90_seconds": secs[math.ceil(.9 * n) - 1],
            "calls": st.mean(r.get("calls", 0) for r in runs)}


def per_case(runs, key):
    d = {}
    for r in runs:
        d.setdefault(r["case"], []).append(r["outcome"] == key)
    return {c: st.mean(v) for c, v in d.items()}


def gate(base_runs, cand_runs, same_fingerprint=False, floors=FLOORS, targets=TARGETS,
         strict_targets=False, ops_only=False, plan=None):
    """plan 是评测前定好的 {题目 ID: 次数}。只比较两边的记录，发现不了两边同时漏跑的题。"""
    if ops_only and same_fingerprint and not (base_runs or cand_runs):
        return {"decision": "免跑", "reasons": ["仅免模型评测，仍要检查并发、超时和完成率"]}
    base, cand = (Counter(r["case"] for r in rs) for rs in (base_runs, cand_runs))
    if plan is not None and (base != plan or cand != plan):
        return {"decision": "补跑", "reasons": ["记录与预定题单或次数不符，先核对漏跑和重复记录"]}
    if base != cand or len(base) < 2:
        return {"decision": "补跑", "reasons": ["同一道题按计划配对，核对两边题目和次数，至少要有两道不同的题"]}
    unfinished = [r for rs in (base_runs, cand_runs) for r in rs if r.get("status", "done") != "done"]
    if unfinished:
        return {"decision": "补跑", "reasons": [f"有 {len(unfinished)} 个任务没跑完，先查原因再补齐，暂不比较质量"]}
    if any(r.get("outcome") not in ("right", "wrong", "unknown") for rs in (base_runs, cand_runs) for r in rs):
        return {"decision": "补跑", "reasons": ["存在缺少有效判分的记录，先核对打分器"]}

    s, reasons, fail, more = summarize(cand_runs), [], False, False
    for ok, msg in ((s["right"] >= floors["right_min"], f"答对率 {s['right']:.0%}（底线 ≥ {floors['right_min']:.0%}）"),
                    (s["tokens"] <= floors["tokens_max"], f"每个任务平均 {s['tokens']:,.0f} token（底线 ≤ {floors['tokens_max']:,}）"),
                    (s["p90_seconds"] <= floors["p90_seconds_max"], f"耗时 p90 {s['p90_seconds']:.1f} 秒（底线 ≤ {floors['p90_seconds_max']}）")):
        if not ok:
            fail = True
            reasons.append("破了底线：" + msg)
    for ok, msg in ((s["right"] >= targets["right_min"], f"答对率 {s['right']:.0%}（目标 ≥ {targets['right_min']:.0%}）"),
                    (s["wrong"] <= targets["wrong_max"], f"答错率 {s['wrong']:.0%}（目标 ≤ {targets['wrong_max']:.0%}）")):
        if not ok:
            if strict_targets:
                fail = True
            reasons.append(("没达到目标（第一版规则会挡下）：" if strict_targets else "没达到目标（不挡发布）：") + msg)
    b_right, c_right = per_case(base_runs, "right"), per_case(cand_runs, "right")
    broke = [c for c, v in b_right.items() if v == 1 and c_right[c] < 0.5]
    if broke:
        fail = True
        reasons.append(f"回归题做坏了：{', '.join(sorted(broke))}")
    bw, cw = per_case(base_runs, "wrong"), per_case(cand_runs, "wrong")
    d = [cw[c] - bw[c] for c in bw]
    mean, half = st.mean(d), 1.96 * st.stdev(d) / math.sqrt(len(d))
    cmp_ = f"答错率比线上 {mean * 100:+.1f} ± {half * 100:.1f} 个点"
    if mean - half > 0:
        fail = True
        reasons.append("显著变差：" + cmp_)
    elif mean > 0.05:
        more = True
        reasons.append("可能变差、还不确定：" + cmp_)
    else:
        reasons.append(cmp_)
    return {"decision": "不过" if fail else ("多跑几遍再定" if more else "通过"), "reasons": reasons, "summary": s}
