"""单元九 · 接了一堆 MCP 服务器以后：40 个工具全给模型，还是让它先搜？

工具目录在 examples/mini_catalog.py：40 个工具，来自 21 个“服务器”，有几组故意相近。8 个问题，每个都有该用的工具。
  A. 全部给：40 个工具的定义每一轮都发。
  B. 按需搜索：一开始只给一个 search_tools(query) 工具；它按字面相似度返回最像的 5 个工具，
     程序把这 5 个的完整定义加进工具列表，模型下一轮就能调用（Anthropic 的工具搜索、Claude Code 的延迟加载都是这个思路）。
每个问题各跑 3 遍。只看“第一个真正的工具调用选得对不对”，选完就停，不真的执行。

    python examples/u09_many_tools.py            # 真调模型（约 120 次）
    python examples/u09_many_tools.py --replay
"""
import json
from copy import deepcopy

from _llm import replay_or_run
from mini_agent import run_agent
from mini_catalog import CATALOG, QUESTIONS

SYSTEM = "你是出行助手，用工具帮用户查信息或办事。今天是 2026-12-14（星期一）。先调用合适的工具，不要先回答。"
SEARCH = {"type": "function", "function": {
    "name": "search_tools", "description": "按关键词搜索可用的工具，返回最相关的 5 个工具的名字和说明；搜到之后就可以直接调用它们",
    "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "想做的事，例如“查高铁余票”"}},
                   "required": ["query"]}}}
BY_NAME = {t["function"]["name"]: t for t in CATALOG}


def bigrams(s):
    s = s.lower()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def search(query, k=5, catalog=CATALOG):
    q = bigrams(query)
    scored = sorted(catalog, key=lambda t: -len(q & bigrams(t["function"]["name"].replace("__", " ") + t["function"]["description"])))
    return [t["function"]["name"] for t in scored[:k]]


def one(question, mode, seed):
    tools = list(CATALOG) if mode == "all" else [SEARCH]
    picked = []

    def execute(name, args):
        if name == "search_tools":
            names = search(args.get("query", ""))
            for n in names:
                if BY_NAME[n] not in tools:
                    tools.append(BY_NAME[n])                  # 同一个列表对象：下一轮调用就带上了新工具
            return json.dumps([{"name": n, "description": BY_NAME[n]["function"]["description"]} for n in names],
                              ensure_ascii=False)
        picked.append(name)
        return "（示例：不真的执行）"

    a = run_agent(question, SYSTEM, tools, execute, max_turns=6, stop_after_tool=lambda: bool(picked), seed=seed)
    searches = [c["args"].get("query") for t in a["trace"] for c in t["calls"] if c["name"] == "search_tools"]
    return {"picked": picked[0] if picked else None, "searches": searches, "llm_calls": len(a["trace"]),
            "prompt_tokens": sum(t["prompt_tokens"] for t in a["trace"]),
            "max_prompt": max(t["prompt_tokens"] for t in a["trace"])}


def run():
    return {mode: [dict(one(q, mode, seed), q=i) for i, (q, _) in enumerate(QUESTIONS) for seed in range(3)]
            for mode in ("all", "search")}


r = replay_or_run("u09_many_tools", run)
avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
for mode, label in (("all", "A. 40 个工具全给"), ("search", "B. 先搜索，再加载")):
    runs = r[mode]
    right = sum(x["picked"] in QUESTIONS[x["q"]][1] for x in runs)
    print(f"{label}：选对 {right}/24，每题调模型 {avg([x['llm_calls'] for x in runs]):.1f} 次，"
          f"单次调用最大输入 {avg([x['max_prompt'] for x in runs]):,.0f} token，每题累计输入 {avg([x['prompt_tokens'] for x in runs]):,.0f} token")
    for x in runs:
        if x["picked"] not in QUESTIONS[x["q"]][1]:
            print(f"    选错：{QUESTIONS[x['q']][0]!r} → {x['picked']}（搜索词 {x['searches']}）")
            # 记录保留了搜索词。用相同的目录和排序还原候选，分清没搜到和搜到却没调。
            for query in x["searches"]:
                candidates = search(query)
                for tool in sorted(QUESTIONS[x["q"]][1]):
                    rank = candidates.index(tool) + 1 if tool in candidates else "未入选"
                    print(f"    候选复核：{tool} 排名 {rank}")
print("\nB 组的搜索词（取每题第 1 遍）：", [x["searches"] for x in r["search"][::3]])

# 单独复核检索，不改变原目录和模型选用工具的记录。
revised = deepcopy(CATALOG)
route = next(t["function"] for t in revised if t["function"]["name"] == "map__route_time")
route["description"] += "，如打车时长"
for x in r["search"]:
    if route["name"] in QUESTIONS[x["q"]][1]:
        for query in x["searches"]:
            print(f"补充打车时长后，首项为 {search(query, catalog=revised)[0]}")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
