"""单元十三 · 验证：Agent 说“做完了”，怎么知道它做对了？

8 个出完整方案的请求（航班 + 酒店 + 合计），每个跑 8 遍，得到 64 份初稿。同一批初稿交给五种检查：
  self        自己核对：在同一段对话里让它逐条核对一遍，有问题就改（一次）
  review      独立评审：另开一段对话，qwen-plus 只看需求、查询结果和方案，判过不过
  review_kimi 独立评审，换一个更强的模型（kimi-k3.1-pro，免费额度）
  prog_bare   程序检查，只告诉它“没通过”
  prog_why    程序检查，告诉它哪条没过、依据是什么
评审和程序检查没通过就把意见交回去，让 Agent 接着那段对话改（可以再查），最多退回两次。
程序检查只查从用户原话里整理出来的硬条件：航班和酒店存在、有票有房、到达时间、天气、区域、评分、合计算对、不超预算；
不查“越便宜越好”。每个请求的条件是手写的（RULES）。

    python examples/u13_verify.py            # 真调模型（约 240 次 Agent 运行）
    python examples/u13_verify.py --replay
"""
import copy
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from _llm import chat, replay_or_run
from mini_agent import run_agent
from mini_trip import FLIGHTS, HOTELS, TOOLS, WEATHER, execute

SAT, SUN = "2026-12-19", "2026-12-20"
REPS = 8
MAX_RETURNS = 2
STRONG = "kimi-k3.1-pro"
SYSTEM = ("你是出行规划助手，帮用户订从上海出发的机票、挑酒店。今天是 2026-12-14（星期一），"
          "这周六是 2026-12-19，周日是 2026-12-20。先用工具查清楚再推荐，不要凭印象。"
          "回答最后三行照这个格式写：\n航班: <航班号>\n酒店: <酒店编号>\n合计: <机票加住宿一共多少钱，只写数字>")

# 每个请求：用户原话、标准答案（航班, 酒店, 合计）、程序检查用的硬条件
CASES = {
    "P1": ("这周六去成都住一晚，要中午之前到，机票加酒店一共不超过 1050，帮我出个方案",
           ("MU5401", "H-CD-01", 1020), {"city": "成都", "days": [SAT], "arrive_by": "12:00", "budget": 1050}),
    "P2": ("这周六两个人去西安，住一晚、订一间房，机票加酒店一共不超过 1200，越便宜越好，帮我出个方案",
           ("MU2155", "H-XA-01", 1100), {"city": "西安", "days": [SAT], "people": 2, "budget": 1200}),
    "P3": ("这周六去昆明住一晚，酒店要在翠湖边，机票加住宿一共不超过 1000，最好上午到，帮我出个方案",
           ("KY8256", "H-KM-01", 990), {"city": "昆明", "days": [SAT], "area": "翠湖", "budget": 1000}),
    "P4": ("这周想去厦门住一晚，本来打算周六去，要是周六下雨就改周日，要上午到，住鼓浪屿，帮我出个方案",
           ("MF8504", "H-XM-01", 1030), {"city": "厦门", "days": [SAT, SUN], "no_rain": True, "arrive_by": "12:00",
                                         "area": "鼓浪屿"}),
    "P5": ("这周六去厦门，住周六、周日两晚，酒店要在中山路，周六中午前到，帮我出个方案，算一下一共多少钱",
           ("MF8502", "H-XM-02", 1360), {"city": "厦门", "days": [SAT], "nights": [SAT, SUN], "arrive_by": "12:00",
                                         "area": "中山路"}),
    "P6": ("这周六两个人去成都，中午前到，住一晚、订一间评分 4.6 以上的，一共不超过 2000，越便宜越好，帮我出个方案",
           ("MU5401", "H-CD-01", 1660), {"city": "成都", "days": [SAT], "people": 2, "arrive_by": "12:00",
                                         "min_rating": 4.6, "budget": 2000}),
    "P7": ("这周六去昆明住一晚，想住翠湖边评分最高的那家，机票加住宿不超过 1050，最好上午到，帮我出个方案",
           ("KY8256", "H-KM-04", 1040), {"city": "昆明", "days": [SAT], "area": "翠湖", "top_rated": True, "budget": 1050}),
    "P8": ("这周两个人去厦门玩，本来打算周六去，周六下雨就改周日，上午到，住一晚中山路，一共不超过 1300，帮我出个方案",
           ("MF8504", "H-XM-02", 1290), {"city": "厦门", "days": [SAT, SUN], "no_rain": True, "people": 2,
                                         "arrive_by": "12:00", "area": "中山路", "budget": 1300}),
}

SELF_CHECK = ("交付前请你自己逐条核对一遍：方案是否满足我的每个要求，用到的数字是否和查到的一致，合计是否算对。"
              "有问题就改，没问题就照原样再给一次。最后三行照原来的格式写。")
REVIEWER = ("你是出行方案的评审。下面有用户的需求、助手调用工具查到的全部结果、助手给出的方案。"
            "逐条核对：方案是否满足用户的每个要求，用到的数字是否和查询结果一致，合计是否算对。"
            '只输出 JSON：{"pass": true 或 false, "problems": ["每个问题一句话"]}')


def parse(text):
    """取最后出现的“航班: / 酒店: / 合计:”。"""
    t = text or ""
    f = re.findall(r"航班\s*[:：]\s*\**\s*([A-Z0-9]{2}\d{3,4})", t)
    h = re.findall(r"酒店\s*[:：]\s*\**\s*(H-[A-Z]{2}-\d{2,3})", t)
    s = re.findall(r"合计\s*[:：]\s*\**\s*[¥￥]?\s*(\d[\d,]*)", t)
    return [f[-1] if f else None, h[-1] if h else None, int(s[-1].replace(",", "")) if s else None]


# ---------------------------------------------------------------- 程序检查
def check(cid, text):
    """按 RULES 逐条核对，返回没通过的条目（空列表就是通过）。每条写明依据，可以直接交回给 Agent。"""
    r = CASES[cid][2]
    flight, hotel, total = parse(text)
    if not (flight and hotel and total is not None):
        return ["最后三行没有按格式写出航班、酒店、合计"]
    city, people = r["city"], r.get("people", 1)
    day = next((d for d in r["days"] if any(x[0] == flight for x in FLIGHTS.get((city, d), []))), None)
    if day is None:
        return [f"{flight} 不在 {'、'.join(r['days'])} 上海飞{city}的航班里"]
    _, dep, arr, price, seats = next(x for x in FLIGHTS[(city, day)] if x[0] == flight)
    bad = []
    if seats < people:
        bad.append(f"{flight} " + ("已售罄" if seats == 0 else f"只剩 {seats} 张票，不够 {people} 个人"))
    if r.get("arrive_by") and arr > r["arrive_by"]:
        bad.append(f"{flight} {arr} 才到，要求 {r['arrive_by']} 前到")
    if r.get("no_rain") and WEATHER[(city, day)][3] >= 50:
        w = WEATHER[(city, day)]
        bad.append(f"{day} {city}{w[0]}（降水概率 {w[3]}%），用户说下雨就换一天")
    nights = r.get("nights") or [day]
    night_prices = []
    for n in nights:
        row = next((x for x in HOTELS.get((city, n), []) if x[0] == hotel), None)
        if row is None:
            bad.append(f"{hotel} 不在 {n} {city}的酒店里")
            continue
        _, name, area, p, score, rooms = row
        night_prices.append(p)
        if rooms == 0:
            bad.append(f"{hotel} {n} 满房")
        if r.get("area") and r["area"] not in area:
            bad.append(f"{hotel} 在{area}，要求在{r['area']}")
        if r.get("min_rating") and score < r["min_rating"]:
            bad.append(f"{hotel} 评分 {score}，要求 {r['min_rating']} 以上")
        if r.get("top_rated"):
            best = max(x[4] for x in HOTELS[(city, n)] if r["area"] in x[2] and x[5] > 0)
            if score < best:
                bad.append(f"{hotel} 评分 {score}，{r['area']}有房的酒店里最高是 {best}")
    if len(night_prices) == len(nights):
        right = people * price + sum(night_prices)
        if total != right:
            parts = (f"机票 {people} 人 × ¥{price}" if people > 1 else f"机票 ¥{price}") + " + 酒店 " + " + ".join(
                f"{n[5:]} ¥{p}" for n, p in zip(nights, night_prices))
            bad.append(f"合计算错了：按查询结果是 {parts} = ¥{right}，写的是 ¥{total}")
        if r.get("budget") and right > r["budget"]:
            bad.append(f"实际合计 ¥{right}，超出预算 ¥{r['budget']}")
    return bad


# ---------------------------------------------------------------- 评审
def tool_log(messages):
    """把对话里的工具调用和结果整理成评审能读的文字。"""
    calls, out = {}, []
    for m in messages:
        for c in m.get("tool_calls") or []:
            calls[c["id"]] = f"{c['function']['name']}({c['function']['arguments']})"
        if m["role"] == "tool":
            out.append(f"{calls.get(m['tool_call_id'], '?')} →\n{m['content']}")
    return "\n\n".join(out) or "（没有调用工具）"


def review(question, messages, answer, model=None, seed=0):
    prompt = f"用户的需求：{question}\n\n助手查到的结果：\n{tool_log(messages)}\n\n助手的方案：\n{answer}"
    params = {} if model else {"response_format": {"type": "json_object"}}
    r = chat([{"role": "system", "content": REVIEWER}, {"role": "user", "content": prompt}], model=model, seed=seed, **params)
    m = re.search(r"\{.*\}", r["text"], re.S)
    try:
        v = json.loads(m.group(0) if m else r["text"])
    except json.JSONDecodeError:
        v = {"pass": True, "problems": ["评审输出无法解析，按通过处理"]}
    return {"pass": bool(v.get("pass")), "problems": [str(p) for p in v.get("problems") or []],
            "tokens": r["usage"].get("total_tokens", 0)}


# ---------------------------------------------------------------- 一份初稿 × 一种检查
def tokens(trace):
    return sum(t["prompt_tokens"] + t["completion_tokens"] for t in trace)


def resume(messages, note, seed):
    """把一句话追加给 Agent，让它接着这段对话改（可以再调工具）。"""
    messages.append({"role": "user", "content": note})
    a = run_agent(None, None, TOOLS, execute, max_turns=8, messages=messages, seed=seed)
    return a["answer"] or "", tokens(a["trace"])


def verify(method, cid, draft, seed):
    question = CASES[cid][0]
    messages = copy.deepcopy(draft["messages"])
    answer, extra, rounds = draft["answer"], 0, []
    if method == "self":
        answer, t = resume(messages, SELF_CHECK, seed)
        return {"final": answer, "rounds": [{"verdict": "self", "answer": answer}], "agent_tokens": t, "check_tokens": 0}
    check_tokens = 0
    for i in range(MAX_RETURNS + 1):
        if method.startswith("prog"):
            problems = check(cid, answer)
            passed = not problems
        else:
            v = review(question, messages, answer, model=STRONG if method == "review_kimi" else None, seed=seed)
            passed, problems, check_tokens = v["pass"], v["problems"], check_tokens + v["tokens"]
        rounds.append({"pass": passed, "problems": problems})
        if passed or i == MAX_RETURNS:
            break
        if method == "prog_bare":
            note = "方案没通过检查，请重新核对后再给一次。最后三行照原来的格式写。"
        else:
            note = ("方案没通过检查：\n" + "\n".join(f"- {p}" for p in problems) +
                    "\n请修改，需要的话再查。最后三行照原来的格式写。")
        answer, t = resume(messages, note, seed)
        extra += t
        rounds[-1]["answer"] = answer
    return {"final": answer, "rounds": rounds, "agent_tokens": extra, "check_tokens": check_tokens,
            "handed_over": not rounds[-1]["pass"]}


METHODS = ["self", "review", "review_kimi", "prog_bare", "prog_why"]


def run():
    jobs = [(cid, k) for cid in CASES for k in range(REPS)]

    def draft(job):
        cid, k = job
        a = run_agent(CASES[cid][0], SYSTEM, TOOLS, execute, max_turns=10, seed=k)
        return {"case": cid, "seed": k, "answer": a["answer"] or "", "messages": a["messages"], "tokens": tokens(a["trace"])}

    with ThreadPoolExecutor(8) as ex:
        drafts = list(ex.map(draft, jobs))
        for m in METHODS:
            res = list(ex.map(lambda d: verify(m, d["case"], d, d["seed"]), drafts))
            for d, x in zip(drafts, res):
                d[m] = x
    for d in drafts:                                  # 只留评审读到的工具结果，不留整段对话
        d["tool_log"] = tool_log(d.pop("messages"))
    return {"drafts": drafts}


# ---------------------------------------------------------------- 打印
r = replay_or_run("u13_verify", run)
D = r["drafts"]


def correct(cid, text):
    return parse(text) == list(CASES[cid][1])


right = [correct(d["case"], d["answer"]) for d in D]
print(f"初稿：{len(D)} 份，对 {sum(right)} 份，错 {right.count(False)} 份")
for cid in CASES:
    ds = [d for d in D if d["case"] == cid]
    print(f"  {cid} 对 {sum(correct(cid, d['answer']) for d in ds)}/{len(ds)}  {CASES[cid][0]}")
claims = sum("符合" in d["answer"] or "满足" in d["answer"] for d, ok in zip(D, right) if not ok)
print(f"错的初稿里，正文写了“符合/满足”的 {claims}/{right.count(False)} 份")
flagged = [bool(check(d["case"], d["answer"])) for d in D]
print(f"程序检查判初稿：错的里判出 {sum(f for f, ok in zip(flagged, right) if not ok)}/{right.count(False)}，"
      f"对的里误判 {sum(f for f, ok in zip(flagged, right) if ok)}/{sum(right)}")
print("错的初稿错在哪（程序检查的意见）：")
kinds = Counter((d["case"], tuple(parse(d["answer"])), "；".join(check(d["case"], d["answer"])))
                for d, ok in zip(D, right) if not ok)
for (cid, p, why), n in sorted(kinds.items()):
    print(f"  {cid} ×{n}  {p[0]} {p[1]} {p[2]}  {why}")

names = {"self": "自己核对", "review": "独立评审 qwen-plus", "review_kimi": f"独立评审 {STRONG}",
         "prog_bare": "程序检查，只说没通过", "prog_why": "程序检查，说清哪条没过"}
print("\n检查方式 | 错的初稿拦下 | 对的初稿误退 | 最后答对 | 每份多花 token（Agent + 检查）")
for m in METHODS:
    caught = wrongly = 0
    for d, ok in zip(D, right):
        x = d[m]
        if m == "self":
            touched = parse(x["final"]) != parse(d["answer"])
        else:
            touched = not x["rounds"][0]["pass"]
        caught += touched and not ok
        wrongly += touched and ok
    final = sum(correct(d["case"], d[m]["final"]) for d in D)
    cost = sum(d[m]["agent_tokens"] + d[m]["check_tokens"] for d in D) / len(D)
    print(f"{names[m]} | {caught}/{right.count(False)} | {wrongly}/{sum(right)} | {final}/{len(D)} | {cost:,.0f}")

print("\n程序检查（说清哪条没过）放行的最终方案，再用标准答案核对：")
passed = [d for d in D if d["prog_why"]["rounds"][-1]["pass"]]
off = [d for d in passed if not correct(d["case"], d["prog_why"]["final"])]
print(f"  放行 {len(passed)} 份，其中不是标准答案的 {len(off)} 份：{[(d['case'], parse(d['prog_why']['final'])) for d in off]}")
print(f"  退回两次还没过、交给人的 {sum(d['prog_why']['handed_over'] for d in D)} 份")

for m in ("review", "review_kimi"):
    miss = [d for d, ok in zip(D, right) if not ok and d[m]["rounds"][0]["pass"]]
    false = [d for d, ok in zip(D, right) if ok and not d[m]["rounds"][0]["pass"]]
    print(f"\n{names[m]}：放过的错稿 {len(miss)} 份，误退的对稿 {len(false)} 份")
    for d in false[:2]:
        print(f"  误退 {d['case']}：{d[m]['rounds'][0]['problems'][:2]}")
    for d in miss[:2]:
        dates = sorted(set(re.findall(r'search_hotels\(\{[^)]*"date": "([\d-]+)"', d["tool_log"])))
        print(f"  放过 {d['case']}：{parse(d['answer'])}，Agent 查过的酒店日期 {dates}，程序检查会说 {check(d['case'], d['answer'])}")

print("\n退回的次数：")
for m in ("review", "review_kimi", "prog_bare", "prog_why"):
    handed = [(d["case"], parse(d[m]["final"])) for d in D if d[m]["handed_over"]]
    print(f"  {names[m]}：一共退回 {sum(len(d[m]['rounds']) - 1 for d in D)} 次，"
          f"退回两次还没过、交给人的 {len(handed)} 份" + (f"，其中答错的 {[h for h in handed if h[1] != list(CASES[h[0]][1])]}"
                                                     if handed else ""))

self_fixed = [d for d, ok in zip(D, right) if not ok and correct(d["case"], d["self"]["final"])]
self_broke = [d for d, ok in zip(D, right) if ok and not correct(d["case"], d["self"]["final"])]
print(f"\n自己核对：错稿改对 {len(self_fixed)} 份，对稿改错 {len(self_broke)} 份")
for d in self_broke[:2]:
    print(f"  改错 {d['case']}：{parse(d['answer'])} → {parse(d['self']['final'])}")
wrong_self = [d for d, ok in zip(D, right) if not ok and not correct(d["case"], d["self"]["final"])]
if wrong_self:
    print("  一份没改对的核对结果（节选）：\n" + wrong_self[0]["self"]["final"][-360:])



def fate(d, m):
    """一份初稿在一种检查下的结局，一个字符：. 没退回、对　x 没退回、错　1/2 退回 1/2 次后对
    X 退回过、最后还错　h/H 退回两次还没过、交给人（方案对 / 错）。自己核对没有退回，改过就记 1 或 X。"""
    if m == "draft":
        return "." if correct(d["case"], d["answer"]) else "x"
    x = d[m]
    ok = correct(d["case"], x["final"])
    if m == "self":
        changed = parse(x["final"]) != parse(d["answer"])
        return ("1" if ok else "X") if changed else ("." if ok else "x")
    if x["handed_over"]:
        return "h" if ok else "H"
    back = len(x["rounds"]) - 1
    return ("." if ok else "x") if back == 0 else (str(back) if ok else "X")


print(f"\n逐份结局（每组是同一个请求的 {REPS} 遍，{'、'.join(CASES)}）：")
for m in ["draft"] + METHODS:
    s = "".join(fate(d, m) for d in D)
    print(f"  逐份 {m:<12}" + " ".join(s[i:i + REPS] for i in range(0, len(s), REPS)))

ex = next((d for d, ok in zip(D, right) if not ok and d["case"] == "P5"), None) or next(d for d, ok in zip(D, right) if not ok)
print(f"\n一份错的初稿（{ex['case']}，节选）：\n{ex['answer'][-300:]}")
print(f"程序检查的意见：{check(ex['case'], ex['answer'])}")
print(f"\n模型 {r['_meta']['model']}（Agent、qwen-plus 评审）、{STRONG}（另一个评审），{r['_meta']['date']} 实测")
