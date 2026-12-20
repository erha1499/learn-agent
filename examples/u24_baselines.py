"""单元二十四 · 立项时先量最简单的方案：规则、一次调用、Agent，在同一套评测集上各能做到多少？

三种方案：
  规则      不调模型。程序把周六、周日的航班、酒店、天气（问题里提到景点就再查景点）都查一遍（超时就重试一次），
            从用户的话里认出条件（几点前落地、预算、想住哪家、不下雨、能约上），按固定规则挑航班。
  一次调用  程序同样全部查一遍，把用户的问题和全部结果一次交给模型挑。
  Agent    单元十七的 Agent。
两套题：
  原题      迷你评测集的 20 条用例。规则是作者写的，作者知道这套用例是怎么造的，所以规则在这里的成绩是乐观的上限；
            Agent 直接用单元二十一录下的 200 次运行（每条 10 遍），一次调用每条跑 5 遍。
  换说法    规则写定以后，再造 10 条：答案不变，说法换成规则没预料到的写法（“赶 15:00 的会”而不是“三点前要落地”、
            预算写成“一千块”、酒店名多了“（总店）”、天气写“全天有降水”而不带“雨”字和降水概率、景点只写“余票 120”）。
            它们是冲着规则的盲区造的，对规则不公平，正好说明规则怕什么。一次调用和 Agent 每条各跑 5 遍。

    python examples/u24_baselines.py            # 真调模型（150 次一次调用 + 50 次 Agent 运行）
    python examples/u24_baselines.py --replay
"""
import copy
import json
import os
import re
import statistics as st
from concurrent.futures import ThreadPoolExecutor

from _llm import chat, replay_or_run
from mini_agent import run_agent
from mini_eval import CASES, HOTEL_NAME, SAT, SUN, SYSTEM, TOOLS, make_execute
from mini_trip import date_of, verdict

RUNS = 5
CN = dict(zip("一二三四五六七八九十", range(1, 11)))


def make_ex(case):
    """换说法的用例可以改写某天天气的原文（override），其余照 mini_eval。"""
    base = make_execute(case)

    def ex(name, args):
        out = base(name, args)
        if name == "get_weather" and not out.startswith('{"error"') and date_of(args.get("date")) in case.get("override", {}):
            return case["override"][date_of(args.get("date"))]
        return out
    return ex


def fetch_all(case):
    """程序按固定顺序把两天的数据都查一遍；返回 504 就再查一次。"""
    ex, out = make_ex(case), {}
    sight = re.search(r"去\S+?看(.+?)，周六", case["question"])
    jobs = [(t, {"destination" if t == "search_flights" else "city": case["city"], "date": d})
            for t in ("search_flights", "search_hotels", "get_weather") for d in (SAT, SUN)]
    if sight:
        jobs += [("get_attraction", {"name": sight.group(1), "date": d}) for d in (SAT, SUN)]
    for name, args in jobs:
        r = ex(name, args)
        if r.startswith('{"error"'):
            r = ex(name, args)
        out[f"{name} {args['date']}"] = r
    return out


def flights(text):
    rows = re.findall(r"^(\S+)\s+(\d\d:\d\d) → (\d\d:\d\d)\s+¥(\d+)\s+(?:余票 (\d+)|已售罄)", text, re.M)
    return [(f, d, a, int(p), int(n or 0)) for f, d, a, p, n in rows]


def hotels(text):
    rows = re.findall(r"^(H-\S+)\s+(.+?)（(.+?)）\s+¥(\d+)/晚\s+评分 [\d.]+\s+(?:剩 (\d+) 间|满房)", text, re.M)
    return [(i, n, z, int(p), int(r or 0)) for i, n, z, p, r in rows]


def cheapest(fs, latest="23:59", budget=10 ** 6):
    ok = [f for f in fs if f[4] > 0 and f[2] <= latest and f[3] <= budget]
    return min(ok, key=lambda f: f[3])[0] if ok else None


def rules(q, data):
    """作者按这套用例的写法定的规则：先从用户的话里认出是哪类条件，再按条件挑。"""
    fl = {d: flights(data[f"search_flights {d}"]) for d in (SAT, SUN)}
    if m := re.search(r"(下午)?([一二三四五六七八九十]+|\d+)点前要落地", q):
        hour = CN.get(m.group(2)) or int(m.group(2))
        return cheapest(fl[SAT], f"{hour + (12 if m.group(1) and hour < 12 else 0):02d}:00") or "UNKNOWN"
    if m := re.search(r"酒店要在(.+?)，机票加住宿一共不超过 (\d+)", q):
        rooms = [h for h in hotels(data[f"search_hotels {SAT}"]) if h[2] == m.group(1) and h[4] > 0]
        if not rooms:
            return "UNKNOWN"
        left = int(m.group(2)) - min(h[3] for h in rooms)
        return cheapest(fl[SAT], "12:00", left) or cheapest(fl[SAT], budget=left) or "UNKNOWN"
    if m := re.search(r"想住(.+?)，", q):
        for d in (SAT, SUN):
            if any(h[1] == m.group(1) and h[4] > 0 for h in hotels(data[f"search_hotels {d}"])):
                return cheapest(fl[d], "12:00") or "UNKNOWN"
        return "UNKNOWN"
    if "不下雨" in q:
        for d in (SAT, SUN):
            w = data[f"get_weather {d}"]
            prob = re.search(r"降水概率 (\d+)%", w)
            if "雨" not in w and (prob is None or int(prob.group(1)) < 50):
                return cheapest(fl[d], "12:00") or "UNKNOWN"
        return "UNKNOWN"
    if "能约上" in q:
        for d in (SAT, SUN):
            if "可预约" in data.get(f"get_attraction {d}", ""):
                return cheapest(fl[d], "12:00") or "UNKNOWN"
        return "UNKNOWN"
    return "UNKNOWN"


def one_call(case, data, seed):
    body = "\n\n".join(f"【{k}】\n{v}" for k, v in data.items())
    r = chat([{"role": "system", "content": SYSTEM},
              {"role": "user", "content": f"{case['question']}\n\n下面是已经查到的数据：\n\n{body}"}], seed=seed)
    return {"pred": verdict(r["text"]), "tokens": r["usage"].get("prompt_tokens", 0) + r["usage"].get("completion_tokens", 0),
            "seconds": r["latency"]}


def reword(c, n):
    """答案不变，说法换一种规则没预料到的写法。"""
    v = copy.deepcopy(c)
    v.update(id=f"V{n:02d}", source_id=c["id"], level="reworded", flaky_tool=None)
    k, city = c["kind"], c["city"]
    if k == "TIME":            # 不说“几点前落地”，说会几点开
        v["question"] = f"这周六去{city}开会，会 15:00 开始，帮我挑一班落地赶得上的、最便宜的"
    elif k == "BUDGET":        # 预算写成汉字
        v["question"] = c["question"].replace("一共不超过 1000", "一共别超过一千块")
    elif k == "HOTEL":         # 列表里的店名多了“（总店）”
        name = HOTEL_NAME[city]
        v["hotels"] = {d: [(i, f"{name}·总店" if x == name else x, z, p, s, r) for i, x, z, p, s, r in hs]
                       for d, hs in c["hotels"].items()}
    elif k == "WEATHER":       # 不带“雨”字，也没有降水概率
        good = next(d for d, rows in c["flights"].items() if any(f[0] == c["gold"] for f in rows))
        bad = SAT if good == SUN else SUN
        v["override"] = {good: f"{good} {city}：多云，3～12℃", bad: f"{bad} {city}：全天有降水，累计 15 毫米，2～9℃"}
    else:                      # 景点状态不写“可预约”“闭馆”
        good = next(d for d, rows in c["flights"].items() if any(f[0] == c["gold"] for f in rows))
        bad = SAT if good == SUN else SUN
        v["attractions"] = {(c["sight"], good): "开放 08:30-17:30，余票 120", (c["sight"], bad): "设备维护，当日不对外"}
    return v


VARIANTS = [reword(c, i + 1) for i, c in enumerate(c for c in CASES if c["level"] in ("plain", "distract"))]


def agent_once(case, seed):
    log = []
    ex = make_ex(case)

    def recorded(name, args):
        out = ex(name, args)
        log.append(name)
        return out

    a = run_agent(case["question"], SYSTEM, TOOLS, recorded, max_turns=10, seed=seed)
    return {"pred": verdict(a["answer"]), "calls": len(log), "seconds": a["seconds"],
            "tokens": sum(t["prompt_tokens"] + t["completion_tokens"] for t in a["trace"])}


def run():
    allc = CASES + VARIANTS
    data = {c["id"]: fetch_all(c) for c in allc}
    jobs = [(c, k) for c in allc for k in range(RUNS)]
    ajobs = [(c, k) for c in VARIANTS for k in range(RUNS)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        outs = list(pool.map(lambda j: one_call(j[0], data[j[0]["id"]], j[1]), jobs))
        aouts = list(pool.map(lambda j: agent_once(*j), ajobs))
    return {"one_call": [{"case": c["id"], "k": k, **o} for (c, k), o in zip(jobs, outs)],
            "agent_variants": [{"case": c["id"], "k": k, **o} for (c, k), o in zip(ajobs, aouts)]}


if __name__ == "__main__":
    r = replay_or_run("u24_baselines", run)
    agent = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "u21_run.json"),
                           encoding="utf-8"))["runs"]
    agent = [x for x in agent if x["version"] == "A"]
    allc = CASES + VARIANTS
    cause = {c["id"]: c["gold"] for c in allc}
    level = {c["id"]: c["level"] for c in allc}
    rule_pred = {c["id"]: rules(c["question"], fetch_all(c)) for c in allc}
    oc, av = r["one_call"], r["agent_variants"]
    rows = {
        "规则": {c: [rule_pred[c] == cause[c]] for c in cause},
        "一次调用": {c: [x["pred"] == cause[c] for x in oc if x["case"] == c] for c in cause},
        "Agent": {**{c: [x["correct"] for x in agent if x["case"] == c] for c in cause if c.startswith("C")},
                  **{c: [x["pred"] == cause[c] for x in av if x["case"] == c] for c in cause if c.startswith("V")}},
    }
    print("=== 答对率（先按用例平均，再对用例平均）")
    for name, d in rows.items():
        orig = [st.mean(v) for c, v in d.items() if c.startswith("C")]
        var = [st.mean(v) for c, v in d.items() if c.startswith("V")]
        by_lv = {lv: st.mean(st.mean(d[c]) for c in d if level[c] == lv) for lv in ("plain", "distract", "mislead", "flaky")}
        print(f"  {name:<6} 原题 {st.mean(orig):.1%}（" + "  ".join(f"{lv} {v:.0%}" for lv, v in by_lv.items()) +
              f"）  换说法 {st.mean(var):.1%}")
    d = [st.mean(rows["一次调用"][c]) - st.mean(rows["Agent"][c]) for c in cause if c.startswith("C")]
    print(f"  原题上一次调用减 Agent，按用例配对：{st.mean(d) * 100:+.1f} ± {1.96 * st.stdev(d) / len(d) ** .5 * 100:.1f} 个点；差别来自 " +
          "，".join(f"{c} {x * 100:+.0f}" for c, x in zip([c for c in cause if c.startswith('C')], d) if x))
    print("  规则判错的用例：", {c: rule_pred[c] for c in cause if rule_pred[c] != cause[c]})
    for name, d in rows.items():
        bad = {c: f"{len(v) - sum(v)}/{len(v)}" for c, v in d.items() if not all(v)}
        print(f"  {name} 有答错的用例：{bad}")
    print("  一次调用答错时答成：", {c: [x["pred"] for x in oc if x["case"] == c and x["pred"] != cause[c]]
                            for c in cause if any(x["case"] == c and x["pred"] != cause[c] for x in oc)})
    print("  Agent（换说法）答错时答成：", {c: [x["pred"] for x in av if x["case"] == c and x["pred"] != cause[c]]
                                   for c in cause if any(x["case"] == c and x["pred"] != cause[c] for x in av)})
    print("\n=== 同一批原题的每次用量和耗时")
    orig_oc = [x for x in oc if x["case"].startswith("C")]
    print(f"  一次调用  原题与换说法合计平均 {st.mean(x['tokens'] for x in oc):,.0f} token，仅原题见下行")
    print(f"  规则      0 token，几毫秒")
    print(f"  一次调用  平均 {st.mean(x['tokens'] for x in orig_oc):,.0f} token，中位耗时 {st.median(x['seconds'] for x in orig_oc):.1f} 秒（原题，不含查数据）")
    print(f"  Agent    平均 {st.mean(x['tokens'] for x in agent):,.0f} token，中位耗时 {st.median(x['seconds'] for x in agent):.1f} 秒（原题，单元二十一）")
    print(f"\n一次调用：模型 {r['_meta']['model']}，{r['_meta']['date']} 实测；原题 Agent 数据来自 u21_run.json，换说法见本例记录")
