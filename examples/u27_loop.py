"""单元二十七 · 上线以后转一圈：一周的线上流量 → 分诊 → 入库 → 修 → 过门禁 → 第二周。

全部用 examples/skeleton/ 的骨架跑。
  模拟流量  每周 100 个会话，问题从 30 道里随机抽：迷你评测集的 20 条，加单元二十四的 10 个变体（其中两道天气题仍用原预报）
            按 30% 的概率设置酒店故障，若查目的地酒店，首次调用就超时（504）
  第一周    v1：单元十七的 Agent
  分诊      不用标准答案的代码信号（单元二十三）标出可疑会话，再随机抽 25 个；两批合起来人工核对（这里用真实标签模拟）。
            答错的按机制分类：一次工具没调就下结论 / 某个工具报错后没再成功过 / 其他
  入库      评测集从 20 条扩成 40 条：原来的 20 条，换说法的 10 条，再加 10 条“酒店查询第一次超时”的版本
            （预算、指定酒店两类里 plain / distract / mislead 的 6 条，加上这两类换说法的 4 条）
  修        v2 = v1 打开两条 harness 规则：工具超时自动重试一次；交卷时检查这类问题的关键工具成功返回过，没有就标记为待转人工，不模拟实际转接
  门禁      v1 和 v2 在新评测集上各跑 3 遍，用 skeleton/gate.py 判（单元二十六）
  对照      用同一份结果比较按运行次数汇总和按原始需求汇总的差别，不更改发布标准
  第二周    v2，换一批随机会话。离线重查预算，核对复核量和多找出的错误

    python examples/u27_loop.py            # 真调模型（约 440 次 Agent 运行）
    python examples/u27_loop.py --replay
"""
import copy
import json
import math
import os
import random
import statistics as st
import tempfile

from _llm import replay_or_run
from mini_eval import AREA, CASES, KEY_TOOLS, KEY_WORDS, SAT, make_execute
from mini_trip import city_of
from skeleton.config import behavior_config, config_id
from skeleton.gate import gate, summarize
from skeleton.gateway import Gateway
from skeleton.store import Store
from skeleton.worker import run_pool
from u24_baselines import VARIANTS

POOL = CASES + VARIANTS
BY_ID = {c["id"]: c for c in POOL}
SESSIONS, FLAKY, SAMPLE, RUNS = 100, 0.3, 25, 3
TIMEOUT = json.dumps({"error": "下游服务超时（504），请稍后重试"}, ensure_ascii=False)


def env(case, flaky):
    """保留录制时的工具环境。两道天气改写题仍走原天气工具，没有采用单元二十四的改写预报。"""
    base, n = make_execute(case), {"err": 0}

    def ex(name, args):
        if flaky and name == "search_hotels" and city_of(args.get("city") or "") == case["city"]:
            n["err"] += 1
            if n["err"] == 1:
                return TIMEOUT
        return base(name, args)
    return ex


def configs():
    v1 = behavior_config()
    v2 = copy.deepcopy(v1)
    v2["harness"] = {"tool_retry": True, "key_evidence": {KEY_WORDS[k]: sorted(v) for k, v in KEY_TOOLS.items()}}
    return v1, v2


def run_batch(cfg, items, tag):
    """items: [(session_id, case_id, flaky)]，每个是一个任务。返回每个任务的记录。"""
    store = Store(os.path.join(tempfile.mkdtemp(), f"{tag}.db"))
    cid = config_id(cfg)
    store.save_config(cid, cfg)
    cond = {}
    for sid, case_id, flaky in items:
        store.submit(BY_ID[case_id]["question"], sid, cid, case_id=case_id)
        cond[sid] = flaky
    run_pool(store, cfg, cid, Gateway(concurrency=8, max_retries=6),
             lambda job: env(BY_ID[job["case_id"]], cond[job["session_id"]]), 8, 120)
    rows = []
    for j in store.jobs():
        ev = store.events(j["job_id"])
        fin = next((e["payload"] for e in ev if e["type"] == "final"), {})
        pred = fin.get("pred")
        rows.append({"session": j["session_id"], "case": j["case_id"], "flaky": cond[j["session_id"]], "status": j["status"],
                     "pred": pred, "model_pred": fin.get("model_pred"),
                     "outcome": "unknown" if pred in (None, "UNKNOWN") else ("right" if pred == BY_ID[j["case_id"]]["gold"] else "wrong"),
                     "calls": [{"name": e["payload"]["name"], "ok": e["payload"]["ok"], "retried": e["payload"].get("retried", False)}
                               for e in ev if e["type"] == "tool"],
                     "tokens": fin.get("tokens", 0), "seconds": round((j["finished"] or j["started"]) - j["started"], 2)})
    return {"config_id": cid, "rows": rows}


def traffic(seed, tag):
    rng = random.Random(seed)
    return [(f"{tag}-{i:03d}", rng.choice(POOL)["id"], rng.random() < FLAKY) for i in range(SESSIONS)]


def eval_items(k):
    items = []
    for c in CASES:
        items.append((f"e{k}-{c['id']}", c["id"], False))
    for v in VARIANTS:
        items.append((f"e{k}-{v['id']}", v["id"], False))
    for c in POOL:
        if c["kind"] in ("BUDGET", "HOTEL") and c["level"] != "flaky":
            items.append((f"e{k}-T{c['id']}", c["id"], True))
    return items


def run():
    v1, v2 = configs()
    week1 = run_batch(v1, traffic(1, "w1"), "week1")
    evals = [it for k in range(RUNS) for it in eval_items(k)]
    gate_v1, gate_v2 = run_batch(v1, evals, "gate-v1"), run_batch(v2, evals, "gate-v2")
    week2 = run_batch(v2, traffic(2, "w2"), "week2")
    return {"v1": config_id(v1), "v2": config_id(v2), "week1": week1, "gate_v1": gate_v1, "gate_v2": gate_v2, "week2": week2}


# ---------- 分析（不调模型） ----------

def signals(r):
    ok = {c["name"] for c in r["calls"] if c["ok"]}
    p = r["model_pred"] if r["model_pred"] is not None else r["pred"]
    unrecovered = any(not c["ok"] and not any(d["ok"] and d["name"] == c["name"] for d in r["calls"][i + 1:])
                      for i, c in enumerate(r["calls"]))
    return {"没给结论": p is None, "工具调得太少": len(r["calls"]) < 2,
            "结论缺关键证据": p not in (None, "UNKNOWN") and not (KEY_TOOLS[BY_ID[r["case"]]["kind"]] & ok),
            "报错没重试成功": unrecovered}


def cluster(r):
    if not r["calls"]:
        return "一次工具没调就下结论"
    if any(not c["ok"] and not any(d["ok"] and d["name"] == c["name"] for d in r["calls"][i + 1:]) for i, c in enumerate(r["calls"])):
        return "某个工具报错后没再成功过"
    return "其他（待核对）"


def by_original(rows):
    """只换汇总方式。把改写和故障版归回原题，保留这次发布前定下的门禁规则。"""
    groups = {}
    for row in rows:
        case = BY_ID[row["case"]]
        key = case.get("source_id", case["id"])
        groups.setdefault(key, []).append(row["outcome"] == "right")
    return groups


def over_budget(row):
    """事后加的检查，不读标准答案。模拟题给定题型、城市、日期、区域和总预算。
    只标出能查到价格且明确超预算的推荐，其余情况不能由这条规则判对。
    """
    case = BY_ID[row["case"]]
    if case["kind"] != "BUDGET":
        return False
    area = AREA[case["city"]]
    rooms = [price for _, _, district, price, _, left in case["hotels"][SAT] if district == area and left > 0]
    fares = [price for flight, _, _, price, _ in case["flights"][SAT] if flight == row["pred"]]
    return bool(rooms and fares and min(rooms) + fares[0] > 1000)


def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def week_report(name, w, rng):
    rows = w["rows"]
    n = len(rows)
    o = {k: sum(r["outcome"] == k for r in rows) for k in ("right", "wrong", "unknown")}
    print(f"  {name}（指纹 {w['config_id']}）：{n} 个会话，真实情况 答对 {o['right']}、答错 {o['wrong']}、待转人工 {o['unknown']}"
          f"（线上看不到）；设置酒店首次超时的 {sum(r['flaky'] for r in rows)} 个")
    flagged = [r for r in rows if any(signals(r).values())]
    sample = rng.sample(rows, SAMPLE)
    sk = sum(r["outcome"] == "wrong" for r in sample)
    lo, hi = wilson(sk, SAMPLE)
    print(f"    代码信号标记 {len(flagged)} 个，其中真错 {sum(r['outcome'] == 'wrong' for r in flagged)} 个；"
          f"随机抽 {SAMPLE} 个核对，错了 {sk} 个，答错率估计 {sk / SAMPLE:.0%}（Wilson 95% 区间 {lo:.0%} ～ {hi:.0%}）")
    calls = [c for r in rows for c in r["calls"]]
    print(f"    工具结果共 {len(calls)} 条，最终报错 {sum(not c['ok'] for c in calls)} 条")
    print(f"    平均调工具 {st.mean(len(r['calls']) for r in rows):.1f} 次，工具报错率 {sum(not c['ok'] for c in calls) / len(calls):.0%}，"
          f"程序自动重试 {sum(c['retried'] for c in calls)} 次，每个会话 {st.mean(r['tokens'] for r in rows):,.0f} token")
    return flagged, sample


if __name__ == "__main__":
    r = replay_or_run("u27_loop", run)
    rng = random.Random(0)
    print(f"v1 = {r['v1']}；v2 = {r['v2']}（打开工具超时重试、交卷检查关键工具）\n")
    print("=== 一、第一周（v1）")
    flagged, sample = week_report("第一周", r["week1"], rng)
    review = {x["session"]: x for x in flagged + sample}
    wrong = [x for x in review.values() if x["outcome"] == "wrong"]
    all_wrong = [x for x in r["week1"]["rows"] if x["outcome"] == "wrong"]
    print(f"  人工核对 {len(review)} 个会话（标记的加随机抽的），找到答错 {len(wrong)} 个，占这一周全部答错（{len(all_wrong)} 个）的 {len(wrong) / len(all_wrong):.0%}")
    print("  按工具记录初筛（核对出来的答错）：")
    for k in ("一次工具没调就下结论", "某个工具报错后没再成功过", "其他（待核对）"):
        xs = [x for x in wrong if cluster(x) == k]
        labels = sorted({x["case"] + ("（设置故障）" if x["flaky"] else "") + "→" + str(x["pred"]) for x in xs})
        print(f"    {k}：{len(xs)} 个  " + "，".join(labels))
    print(f"    按题库价格核对，其中超预算 {sum(over_budget(x) for x in wrong)} 个")
    print("\n=== 二、门禁：v1 和 v2 在扩充后的 40 条评测集上各跑 3 遍")
    flat = {tag: [dict(x, calls=len(x["calls"]), case=x["case"] + ("-T" if x["flaky"] else "")) for x in r[tag]["rows"]]
            for tag in ("gate_v1", "gate_v2")}
    for tag in ("gate_v1", "gate_v2"):
        s = summarize(flat[tag])
        print(f"  {'v1' if tag == 'gate_v1' else 'v2'}：答对 {s['right']:.0%}  答错 {s['wrong']:.0%}  待转人工 {s['unknown']:.0%}  "
              f"每次 {s['tokens']:,.0f} token  耗时 p90 {s['p90_seconds']:.1f} 秒")
    for part, pick in (("原来的 20 条", lambda x: x["case"].startswith("C") and not x["flaky"]),
                       ("换说法的 10 条", lambda x: x["case"].startswith("V") and not x["flaky"]), ("超时版本的 10 条", lambda x: x["flaky"])):
        cells = []
        for tag in ("gate_v1", "gate_v2"):
            xs = [x for x in r[tag]["rows"] if pick(x)]
            cells.append(f"{'v1' if tag == 'gate_v1' else 'v2'} 对/错/转 {sum(x['outcome'] == 'right' for x in xs)}/{sum(x['outcome'] == 'wrong' for x in xs)}/{sum(x['outcome'] == 'unknown' for x in xs)}")
        print(f"    {part}：" + "   ".join(cells))
    plan = {cid + ("-T" if flaky else ""): RUNS for _, cid, flaky in eval_items(0)}
    g = gate(flat["gate_v1"], flat["gate_v2"], plan=plan)
    print(f"  门禁结论：{g['decision']}")
    for reason in g["reasons"]:
        print(f"    - {reason}")
    print("  补充对照：每次运行等权，还是每个原始需求等权？")
    for tag in ("gate_v1", "gate_v2"):
        rows = r[tag]["rows"]
        groups = by_original(rows)
        pooled = st.mean(x["outcome"] == "right" for x in rows)
        equal = st.mean(st.mean(group) for group in groups.values())
        detail = "，".join(f"{BY_ID[k]['city']} {sum(groups[k])}/{len(groups[k])}" for k in ("C06", "C08"))
        print(f"    {tag}：{detail}。按 {len(rows)} 次运行平均 {pooled:.1%}，按 {len(groups)} 个原始需求平均 {equal:.1%}")
    print("  同一原题的变体并非独立样本。门禁的逐题区间仅供参考，两种平均都不代表真实流量。")
    print("\n=== 三、第二周（v2）")
    week_report("第二周", r["week2"], rng)
    print("\n=== 四、两周对比（真实情况，线上看不到；每 100 个会话）")
    for w in ("week1", "week2"):
        rows = r[w]["rows"]
        by = {}
        for x in rows:
            if x["outcome"] == "wrong":
                k = cluster(x)
                by[k] = by.get(k, 0) + 1
        print(f"  {'第一周 v1' if w == 'week1' else '第二周 v2'}：答错 {sum(x['outcome'] == 'wrong' for x in rows)}，待转人工 {sum(x['outcome'] == 'unknown' for x in rows)}；"
              f"答错按记录：{by}")
    w1, w2 = r["week1"]["rows"], r["week2"]["rows"]
    flagged2 = [x for x in w2 if any(signals(x).values())]
    print(f"  第二周被代码信号标记的 {len(flagged2)} 个：" + "，".join(f"{x['case']}（{ {'right': '答对', 'wrong': '答错', 'unknown': '待转人工'}[x['outcome']] }）" for x in flagged2) +
          f"；第二周的 {sum(x['outcome'] == 'wrong' for x in w2)} 个答错，代码信号只标出 {sum(x['outcome'] == 'wrong' for x in flagged2)} 个")
    hard = [c for c in BY_ID if any(x["case"] == c and cluster(x) == "其他（待核对）" and x["outcome"] == "wrong" for x in w1 + w2)]
    print(f"  流量组成：有待核对错误的题（{', '.join(sorted(hard))}），第一周抽到 {sum(x['case'] in hard for x in w1)} 次，第二周 {sum(x['case'] in hard for x in w2)} 次")
    both = sorted({x["case"] for x in w1} & {x["case"] for x in w2})
    d = [st.mean(x["outcome"] == "wrong" for x in w2 if x["case"] == c) - st.mean(x["outcome"] == "wrong" for x in w1 if x["case"] == c) for c in both]
    print(f"  按题配对（两周都出现过的 {len(both)} 道）：第二周减第一周的答错率 {st.mean(d) * 100:+.1f} ± {1.96 * st.stdev(d) / math.sqrt(len(d)) * 100:.1f} 个点")
    print("\n=== 五、质量 SLO 要抽多少个会话核对（答错率目标 ≤ 10%，用 Wilson 区间的上限判断）")
    for n, k in ((100, 5), (200, 10), (127, 6), (127, 7)):
        lo, hi = wilson(k, n)
        print(f"  抽 {n} 个、错 {k} 个：区间 {lo:.1%} ～ {hi:.1%}，上限{'符合' if hi <= .10 else '不符合'}目标")
    print("\n=== 六、离线补查预算（题库提供区域和价格，周六住一晚，总预算 1000）")
    for name, rows in (("第一周", w1), ("第二周", w2)):
        old = {x["session"] for x in rows if any(signals(x).values())}
        new = {x["session"] for x in rows if over_budget(x)}
        errors = {x["session"] for x in rows if x["outcome"] == "wrong"}
        print(f"  {name}：原信号找到 {len(old & errors)}/{len(errors)}，预算检查标出 {len(new)}，"
              f"新增真错 {len((new - old) & errors)}，两类合计标出 {len(old | new)}、真错 {len((old | new) & errors)}")

    print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
