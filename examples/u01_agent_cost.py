"""单元一 · 把这个零件放进一个 Agent：一次任务调几次模型、花多少 token、多少钱、多少秒？

用后面单元三会从零写出的最小 Agent（examples/mini_agent.py），让它一次处理 4 个出行请求，各跑 2 遍：
  干净：每个工具返回几行到十几行
  结果刷屏：航班查询不按日期过滤，一次返回这条航线未来 30 天的全部航班（每次约 300 行，接口写得不好时很常见）
记下：调模型次数、单次调用最大输入、累计输入和输出、输入占比、命中缓存的 token、花费（按 2026-11 qwen-plus 公开价）、耗时。

    python examples/u01_agent_cost.py            # 真调模型（约 10 次，刷屏那组输入上万 token）
    python examples/u01_agent_cost.py --replay
"""
import copy

from _llm import replay_or_run
from mini_agent import run_agent
from mini_trip import SCENARIOS, SYSTEM, TOOLS, execute, execute_all_flights

Q = ("今天有 4 个出行请求，帮我逐个处理：\n" + "\n".join(f"{sid}：{s['question']}" for sid, s in SCENARIOS.items())
     + "\n最后每个请求一行，格式：S编号: 航班号")
NOISY_TOOLS = copy.deepcopy(TOOLS)
NOISY_TOOLS[0]["function"]["description"] = "查询从上海出发、飞往一个城市的航班（返回这条航线未来 30 天的全部航班）"
PRICE_IN, PRICE_OUT = 0.8, 2.0          # 元/百万 token；隐式缓存命中按输入价的 20%
noisy = execute_all_flights


def one(world, seed):
    tools, ex = (TOOLS, execute) if world == "clean" else (NOISY_TOOLS, noisy)
    a = run_agent(Q, SYSTEM.split("回答最后一行写")[0] + "按用户要求的格式给出每个请求推荐的航班号。", tools, ex, max_turns=15, seed=seed)
    t = a["trace"]
    inp, out, cached = (sum(x[k] for x in t) for k in ("prompt_tokens", "completion_tokens", "cached_tokens"))
    cost = ((inp - cached) * PRICE_IN + cached * PRICE_IN * 0.2 + out * PRICE_OUT) / 1e6
    return {"calls": len(t), "peak": max(x["prompt_tokens"] for x in t), "input": inp, "output": out, "cached": cached,
            "cost": round(cost, 5), "seconds": a["seconds"], "llm_seconds": round(sum(x["seconds"] for x in t), 1)}


def run():
    return {w: [one(w, s) for s in range(2)] for w in ("clean", "noisy")}


r = replay_or_run("u01_agent_cost", run)
for w, label in (("clean", "干净"), ("noisy", "结果刷屏")):
    for i, x in enumerate(r[w], 1):
        print(f"{label} 第 {i} 遍：调模型 {x['calls']} 次，单次最大输入 {x['peak']:,}，累计输入 {x['input']:,} / 输出 {x['output']:,}"
              f"（输入占 {x['input'] / (x['input'] + x['output']):.0%}），命中缓存 {x['cached']:,}，花费 ¥{x['cost']:.4f}，"
              f"耗时 {x['seconds']} 秒（其中等模型 {x['llm_seconds']} 秒）")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
