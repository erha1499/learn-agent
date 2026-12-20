"""单元二十六 · 发布门禁：改提示词、改运维参数、换模型，都走同一道门。

线上版本是单元十七的 Agent（模型写的是别名 qwen-plus）。六个候选改动，都用 examples/skeleton/ 的骨架跑：
  运维：worker 4 → 8                 只改运维参数，指纹不变，不用跑
  提示词：证据不足说不知道            单元二十四的 U 版本
  提示词：最多查两次            “为了更快”加的一句
  模型：钉到 qwen-plus-2025-12-01     同一请求碰巧用量一致，不能据此推断别名实际指向
  模型：qwen-plus-2025-01-25          同一系列早一年的快照
  模型：deepseek-v4.1-flash           另一家的模型，默认开着思考
线上版本和五个改变行为配置的候选，都在迷你评测集的 20 条用例上各跑 3 遍。门禁的规则在 skeleton/gate.py。
最后用线上版本和“最多查两次”的数据，估算灰度时要多少个会话才看得出变差。

    python examples/u26_gate.py            # 真调模型（360 次 Agent 运行）
    python examples/u26_gate.py --replay
"""
import copy
import math
import os
import statistics as st
import tempfile

from _llm import replay_or_run
from mini_eval import CASES, make_execute
from skeleton.config import behavior_config, config_id, ops_config
from skeleton.gate import gate, summarize
from skeleton.gateway import Gateway
from skeleton.store import Store
from skeleton.worker import run_pool

RUNS = 3
BY_ID = {c["id"]: c for c in CASES}
ABSTAIN = ("如果关键的信息查不到（超时、报错，重试后仍然失败），或者查到的结果不足以确定该推荐哪班，不要猜："
           "最后一行写“推荐: UNKNOWN”，并说明还缺什么信息。")
FAST = "为了尽快给出推荐，最多调用两次工具就下结论。"


def candidates():
    base = behavior_config()
    out = {}
    for name, kind, value in (("提示词：证据不足说不知道", "prompt", ABSTAIN), ("提示词：最多查两次", "prompt", FAST),
                              ("模型：钉到 qwen-plus-2025-12-01", "model", "qwen-plus-2025-12-01"),
                              ("模型：qwen-plus-2025-01-25", "model", "qwen-plus-2025-01-25"),
                              ("模型：deepseek-v4.1-flash", "model", "deepseek-v4.1-flash")):
        c = copy.deepcopy(base)
        if kind == "prompt":
            c["system_prompt"] += value
        else:
            c["model"] = value
        out[name] = c
    return base, out


def evaluate(cfg):
    store = Store(os.path.join(tempfile.mkdtemp(), "gate.db"))
    cid = config_id(cfg)
    store.save_config(cid, cfg)
    for k in range(RUNS):
        for c in CASES:
            store.submit(c["question"], f"s-{c['id']}-{k}", cid, case_id=c["id"])
    run_pool(store, cfg, cid, Gateway(concurrency=8, max_retries=6), lambda job: make_execute(BY_ID[job["case_id"]]), 8, 120)
    runs = []
    for j in store.jobs():
        ev = store.events(j["job_id"])
        fin = next((e["payload"] for e in ev if e["type"] == "final"), {})
        pred = fin.get("pred")
        outcome = "unknown" if pred in (None, "UNKNOWN") else ("right" if pred == BY_ID[j["case_id"]]["gold"] else "wrong")
        runs.append({"case": j["case_id"], "status": j["status"], "error": j["error"], "pred": pred, "outcome": outcome,
                     "tokens": fin.get("tokens") or sum(e["payload"]["usage"].get("prompt_tokens", 0) + e["payload"]["usage"].get("completion_tokens", 0)
                                                        for e in ev if e["type"] == "model"),
                     "seconds": round((j["finished"] or j["started"]) - j["started"], 2),
                     "calls": sum(e["type"] == "tool" for e in ev)})
    return {"config_id": cid, "model": cfg["model"], "runs": runs}


def run():
    base, cands = candidates()
    out = {"baseline": evaluate(base)}
    for name, c in cands.items():
        out[name] = evaluate(c)
    return out


def n_two_props(p0, p1, za=1.96, zb=0.84):
    pb = (p0 + p1) / 2
    return math.ceil((za * math.sqrt(2 * pb * (1 - pb)) + zb * math.sqrt(p0 * (1 - p0) + p1 * (1 - p1))) ** 2 / (p1 - p0) ** 2)


if __name__ == "__main__":
    r = replay_or_run("u26_gate", run)
    base = r["baseline"]
    b = summarize(base["runs"])
    print(f"线上版本：指纹 {base['config_id']}，模型 {base['model']}；答对 {b['right']:.0%}，答错 {b['wrong']:.0%}，不知道 {b['unknown']:.0%}，"
          f"每次 {b['tokens']:,.0f} token，耗时 p90 {b['p90_seconds']:.1f} 秒，调工具 {b['calls']:.1f} 次\n")
    cfg0 = behavior_config()
    ops_same = config_id(cfg0) == base["config_id"]
    ops = gate([], [], same_fingerprint=ops_same, ops_only=True)
    print(f"=== 运维：worker {ops_config()['workers']} → 8：指纹 {config_id(cfg0)}，{'和线上相同' if ops_same else '变了'} → {ops['decision']}，仅指模型评测\n")
    plan = {cid: RUNS for cid in BY_ID}
    for name, c in r.items():
        if name in ("baseline", "_meta"):
            continue
        g = gate(base["runs"], c["runs"], plan=plan)
        g0 = gate(base["runs"], c["runs"], strict_targets=True, plan=plan)
        s = summarize(c["runs"])
        print(f"=== {name}：指纹 {c['config_id']} → {g['decision']}（第一版规则：{g0['decision']}）")
        bad = [x for x in c["runs"] if x["status"] != "done"]
        print(f"    答对 {s['right']:.0%}  答错 {s['wrong']:.0%}  不知道 {s['unknown']:.0%}  每次 {s['tokens']:,.0f} token  "
              f"耗时 p90 {s['p90_seconds']:.1f} 秒  调工具 {s['calls']:.1f} 次  没跑完的任务 {len(bad)}" +
              (f"（{', '.join(sorted({x['case'] for x in bad}))}）" if bad else ""))
        for reason in g["reasons"]:
            print(f"    - {reason}")
    fast = r["提示词：最多查两次"]["runs"]
    print(f"  最多查两次的提示下，实际超过两次的任务 {sum(x['calls'] > 2 for x in fast)}/{len(fast)}")
    # 在副本上做缺题对照。两边少掉同一题的三次运行，剩下的记录仍可配对。
    omit = next(iter(plan))
    reduced = [[row for row in runs if row["case"] != omit] for runs in (base["runs"], fast)]
    check = gate(*reduced, plan=plan)
    assert check["decision"] == "补跑"
    print(f"  两版同时去掉 {omit}，各剩 {len(reduced[0])} 条。对照原定题单 → {check['decision']}")
    print("\n=== 灰度要多少个会话才看得出变差（每组，80% 把握，双侧 5%）")
    p0 = b["wrong"]
    for d in (0.05, 0.10, 0.20):
        print(f"  答错率从 {p0:.0%} 变成 {p0 + d:.0%}：每组约 {n_two_props(p0, p0 + d)} 个会话")
    a, f = [x["calls"] for x in base["runs"]], [x["calls"] for x in fast]
    sd = math.sqrt((st.variance(a) + st.variance(f)) / 2)
    delta = st.mean(a) - st.mean(f)
    print(f"  调工具次数从 {st.mean(a):.1f} 降到 {st.mean(f):.1f}（标准差约 {sd:.2f}）：每组约 {math.ceil(2 * (1.96 + 0.84) ** 2 * sd ** 2 / delta ** 2)} 个会话")
    print(f"\n{r['_meta']['date']} 实测")
