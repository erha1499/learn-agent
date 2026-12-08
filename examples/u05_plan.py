"""单元五 · 边查边定（ReAct）和先计划后执行，各在什么时候赢？

三种做法处理同样的请求，各跑 5 遍：
  边查边定：单元四的循环（mini_agent.run_agent），每查一次都先看结果，再决定下一步。
  先计划：  先让模型列出要调的全部工具和参数（不调工具、看不到结果），程序照单执行，再把结果一次给它作答。
            模型调 2 次：列计划、作答。
  先计划，看结果再补查：作答那一步允许它再列一批要补查的，程序执行完再给它，最多补 3 次。

请求：迷你出行现场的 S1～S4，加上单元九的“协议酒店”那一题：get_hotel 要酒店编号，用户没给，
猜错时报错里写了编号格式和成都现有的酒店（哪家是协议酒店）。S1～S4 看最后一行推荐对不对，协议酒店看有没有查到 H-CD-02。

    python examples/u05_plan.py            # 真调模型（约 230 次）
    python examples/u05_plan.py --replay
"""
import json
import re

from _llm import chat, replay_or_run
from mini_agent import run_agent
from mini_trip import HOTELS, SCENARIOS, SYSTEM, TOOLS, date_of, execute, verdict

SEEDS = range(5)

# ---------------------------------------------------------------- 协议酒店（同 u09_errors 的 B 组报错）
HOTEL_Q = "这周六去成都出差，公司协议酒店那晚还有房吗？"
GET_HOTEL = {"type": "function", "function": {
    "name": "get_hotel",
    "description": "查询一家酒店某天入住的房态和价格",
    "parameters": {"type": "object", "properties": {
        "hotel_id": {"type": "string", "description": "酒店编号"},
        "date": {"type": "string", "description": "入住日期，YYYY-MM-DD"}},
        "required": ["hotel_id", "date"]}}}
CD = {h[0]: h for h in HOTELS[("成都", "2026-12-19")]}
KNOWN = "、".join(f"{i}（{h[1]}{'，公司协议酒店' if i == 'H-CD-02' else ''}）" for i, h in CD.items())


def hotel_execute(name, args):
    h = CD.get((args.get("hotel_id") or "").strip())
    if name == "get_hotel" and h and date_of(args.get("date")) == "2026-12-19":
        return f"{h[0]}  {h[1]}（{h[2]}）  2026-12-19 入住  ¥{h[3]}/晚  " + (f"剩 {h[5]} 间" if h[5] else "满房")
    return json.dumps({"error": f"找不到酒店 {args.get('hotel_id')!r}。酒店编号形如 H-CD-01。成都现有酒店：{KNOWN}"},
                      ensure_ascii=False)


CASES = {sid: {"question": s["question"], "tools": TOOLS, "execute": execute, "gold": s["gold"]}
         for sid, s in SCENARIOS.items()}
CASES["HOTEL"] = {"question": HOTEL_Q, "tools": [GET_HOTEL], "execute": hotel_execute, "gold": "H-CD-02"}

# ---------------------------------------------------------------- 先计划
PLAN = ("先不要回答，也不要调用工具。列出为了回答这个请求要调用的全部工具和参数，只输出一个 JSON 数组，"
        '形如 [{"tool": "工具名", "args": {...}}]。程序会按顺序执行，执行完把结果全部给你，你再作答。\n\n可用的工具：\n')
ANSWER = "以上是计划的执行结果。请根据这些结果回答，不能再查了。"
REPLAN = ("以上是执行结果。如果已经能回答，就直接回答；如果还需要再查，只输出要补查的 JSON 数组，"
          '形如 [{"tool": "工具名", "args": {...}}]，不要写别的。')


def tools_text(tools):
    return json.dumps([t["function"] for t in tools], ensure_ascii=False)


def parse_plan(text):
    """从回复里取出第一个 JSON 数组；取不出来返回 None（说明它直接作答了）。"""
    m = re.search(r"\[\s*\{.*\}\s*\]", text or "", re.S)
    if not m:
        return None
    try:
        steps = json.loads(m.group())
    except json.JSONDecodeError:
        return None
    return [s for s in steps if isinstance(s, dict) and s.get("tool")]


def run_steps(steps, ex):
    lines, calls = [], []
    for i, s in enumerate(steps, 1):
        args = s.get("args") or {}
        result = ex(s["tool"], args)
        calls.append({"name": s["tool"], "args": args})
        lines.append(f"{i}. {s['tool']} {json.dumps(args, ensure_ascii=False)}\n{result}")
    return "\n\n".join(lines), calls


def plan_execute(case, seed, replans):
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": case["question"] + "\n\n" + PLAN + tools_text(case["tools"])}]
    llm, tokens, calls, plans = 0, 0, [], []

    def ask():
        nonlocal llm, tokens
        r = chat(messages, seed=seed)
        llm += 1
        tokens += r["usage"].get("prompt_tokens", 0) + r["usage"].get("completion_tokens", 0)
        messages.append({"role": "assistant", "content": r["text"]})
        return r["text"]

    text = ask()
    steps = parse_plan(text)
    rounds = 0
    while steps:
        plans.append(steps)
        results, done = run_steps(steps, case["execute"])
        calls += done
        last = rounds >= replans
        messages.append({"role": "user", "content": results + "\n\n" + (ANSWER if last else REPLAN)})
        text = ask()
        steps = None if last else parse_plan(text)
        rounds += 1
    return {"answer": text, "llm_calls": llm, "tokens": tokens, "calls": calls, "plans": plans}


def react(case, seed):
    a = run_agent(case["question"], SYSTEM, case["tools"], case["execute"], max_turns=10, seed=seed)
    calls = [{"name": c["name"], "args": c["args"]} for t in a["trace"] for c in t["calls"]]
    return {"answer": a["answer"] or "", "llm_calls": len(a["trace"]), "calls": calls,
            "tokens": sum(t["prompt_tokens"] + t["completion_tokens"] for t in a["trace"])}


def score(cid, out):
    if cid == "HOTEL":
        return any(c["args"].get("hotel_id") == "H-CD-02" for c in out["calls"] if isinstance(c["args"], dict))
    return verdict(out["answer"]) == CASES[cid]["gold"]


MODES = {"react": lambda c, s: react(c, s),
         "plan": lambda c, s: plan_execute(c, s, replans=0),
         "replan": lambda c, s: plan_execute(c, s, replans=3)}


def run():
    out = {}
    for mode, fn in MODES.items():
        out[mode] = {}
        for cid, case in CASES.items():
            runs = []
            for seed in SEEDS:
                x = fn(case, seed)
                x["right"] = score(cid, x)
                x["pred"] = "H-CD-02" if cid == "HOTEL" and x["right"] else verdict(x["answer"])
                x["answer"] = x["answer"][-300:]
                runs.append(x)
            out[mode][cid] = runs
    return out


r = replay_or_run("u05_plan", run)
meta = r.pop("_meta")
avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
LABEL = {"react": "边查边定", "plan": "先计划", "replan": "先计划，看结果再补查"}
n = len(SEEDS)
print(f"{'':<24}" + "".join(f"{cid:>8}" for cid in CASES) + f"{'答对':>8}{'调模型':>8}{'调工具':>8}{'token':>8}")
for mode, cases in r.items():
    allruns = [x for runs in cases.values() for x in runs]
    print(f"{LABEL[mode]:<20}" + "".join(f"{sum(x['right'] for x in runs):>6}/{n}" for runs in cases.values())
          + f"{sum(x['right'] for x in allruns):>5}/{len(allruns)}{avg([x['llm_calls'] for x in allruns]):>8.1f}"
          f"{avg([len(x['calls']) for x in allruns]):>8.1f}{avg([x['tokens'] for x in allruns]):>8.0f}")
print()
for mode in ("plan", "replan"):
    print(f"--- {LABEL[mode]}：每遍的计划（工具 参数）")
    for cid, runs in r[mode].items():
        for x in runs[:2]:
            first = [f"{s['tool']}({','.join(str(v) for v in (s.get('args') or {}).values())})" for s in x["plans"][0]] if x["plans"] else []
            print(f"  {cid:<6} 第一份计划 {len(first)} 步：{' '.join(first)[:110]}   补查 {max(len(x['plans']) - 1, 0)} 次  推荐 {x['pred']}")
print()
for mode in r:
    for cid in ("S4", "HOTEL"):
        print(f"{LABEL[mode]} {cid}：推荐 {[x['pred'] for x in r[mode][cid]]}  调工具 {[len(x['calls']) for x in r[mode][cid]]}")
print(f"\n模型 {meta['model']}，{meta['date']} 实测")
