"""单元七 · 子 Agent：一次要处理 4 个出行请求，自己挨个查，还是每个请求交给一个子 Agent？

  A. 单个 Agent：3 个查询工具，4 个请求的所有查询结果都留在它自己的上下文里。
  B. 主 Agent + 子 Agent：主 Agent 只有一个工具 plan_trip(request)。每次调用，程序另起一个全新的
     run_agent（子 Agent，有 3 个查询工具），子 Agent 查完只把最后的推荐文字交回来，中间过程不进主 Agent 的上下文。
各跑 3 遍，比：4 个请求各自答对几个、主 Agent 单次调用的最大输入（上下文峰值）、所有 Agent 加起来的 token 和调用次数。
两种现场：
  干净：和单元四一样，每个工具结果都很短。
  嘈杂：航班查询不按日期过滤，一次返回这条航线未来 30 天的全部航班（每次约 300 行）。

    python examples/u07_subagent.py            # 真调模型（约 120 次，嘈杂那组每次输入上万 token）
    python examples/u07_subagent.py --replay
"""
import copy
import re

from _llm import replay_or_run
from mini_agent import run_agent
from mini_trip import SCENARIOS, SYSTEM, TOOLS, execute, execute_all_flights, verdict

INSTANCES = {sid: s["gold"] for sid, s in SCENARIOS.items()}
QUESTION = ("今天有 4 个出行请求，帮我逐个处理：\n" + "\n".join(f"{sid}：{s['question']}" for sid, s in SCENARIOS.items())
            + "\n最后每个请求一行，格式：S编号: 航班号")
PARENT_SYSTEM = SYSTEM.split("回答最后一行写")[0] + "按用户要求的格式给出每个请求推荐的航班号。"
INVESTIGATE = {"type": "function", "function": {
    "name": "plan_trip",
    "description": "派一个助手去处理一个出行请求，它会自己查航班、酒店和天气，返回推荐",
    "parameters": {"type": "object", "properties": {"request": {"type": "string", "description": "这个请求的原文"}},
                   "required": ["request"]}}}


def parse(answer):
    found = dict(re.findall(r"(S[1-4])\**\s*[:：]\s*\**\s*([A-Z0-9]{2}\d{3,4})", answer or ""))
    return {sid: found.get(sid) for sid in INSTANCES}


def stats(trace):
    return {"calls": len(trace), "tokens": sum(t["prompt_tokens"] + t["completion_tokens"] for t in trace),
            "peak": max(t["prompt_tokens"] for t in trace)}


NOISY_TOOLS = copy.deepcopy(TOOLS)
NOISY_TOOLS[0]["function"]["description"] = "查询从上海出发、飞往一个城市的航班（返回这条航线未来 30 天的全部航班）"
noisy_execute = execute_all_flights


def single(seed, tools=TOOLS, ex=execute):
    a = run_agent(QUESTION, PARENT_SYSTEM, tools, ex, max_turns=20, seed=seed)
    s = stats(a["trace"])
    return {"pred": parse(a["answer"]), "parent_peak": s["peak"], "parent_calls": s["calls"],
            "total_calls": s["calls"], "total_tokens": s["tokens"]}


def with_subagents(seed, tools=TOOLS, ex=execute):
    children = []

    def run_child(name, args):
        if name != "plan_trip":
            return '{"error": "没有这个工具"}'
        c = run_agent(args.get("request") or "", SYSTEM, tools, ex, seed=seed)
        children.append(stats(c["trace"]) | {"verdict": verdict(c["answer"])})
        return c["answer"] or "子 Agent 没有给出推荐"

    a = run_agent(QUESTION, PARENT_SYSTEM, [INVESTIGATE], run_child, max_turns=10, seed=seed)
    p = stats(a["trace"])
    return {"pred": parse(a["answer"]), "parent_peak": p["peak"], "parent_calls": p["calls"],
            "children": children, "total_calls": p["calls"] + sum(c["calls"] for c in children),
            "total_tokens": p["tokens"] + sum(c["tokens"] for c in children)}


def run():
    out = {}
    for world, tools, ex in (("clean", TOOLS, execute), ("noisy", NOISY_TOOLS, noisy_execute)):
        out[world] = {"single": [single(s, tools, ex) for s in range(3)],
                      "subagent": [with_subagents(s, tools, ex) for s in range(3)]}
    return out


r = replay_or_run("u07_subagent", run)
avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
print("问题：", QUESTION)
for world, wlabel in (("clean", "干净现场"), ("noisy", "嘈杂现场（航班查询每次多返回约 300 行）")):
    print(f"\n--- {wlabel}")
    for mode, label in (("single", "A. 单个 Agent"), ("subagent", "B. 主 Agent + 子 Agent")):
        runs = r[world][mode]
        right = [sum(x["pred"][i] == g for i, g in INSTANCES.items()) for x in runs]
        print(f"{label}：每遍答对 {right}（共 4 个），主 Agent 上下文峰值 {avg([x['parent_peak'] for x in runs]):,.0f} token，"
              f"主 Agent 调模型 {avg([x['parent_calls'] for x in runs]):.1f} 次；"
              f"所有 Agent 合计调模型 {avg([x['total_calls'] for x in runs]):.1f} 次、{avg([x['total_tokens'] for x in runs]):,.0f} token")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
