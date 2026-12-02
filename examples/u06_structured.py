"""单元六 · 让模型输出程序能用的 JSON：四种做法，哪种靠得住？

任务：把用户的一条出行请求整理成订单草稿 JSON（目的地、消费档次、要求、最早出发时间）。4 条消息，其中一条没提目的地，一条没提时间。
四种做法，每条消息各跑 5 遍（每次换 seed），共 20 次：
  A. 只靠提示词：“只输出 JSON，字段如下……”；A+ 是在 A 的基础上，校验失败就把错误发回去让它改一次
  B. JSON 模式：response_format={"type": "json_object"}，保证是合法 JSON，不管字段
  C. JSON Schema 严格模式：response_format 里给出 schema，strict=true
  D. 强制工具调用：把 schema 写成一个工具的参数，tool_choice 指定必须调它
程序校验：能不能直接 json.loads、字段和类型对不对、消费档次是不是三选一、时间是不是 HH:MM；再对标准答案看值对不对。

    python examples/u06_structured.py            # 真调模型（约 110 次，每次很短）
    python examples/u06_structured.py --replay
"""
import json
import re
import urllib.error

from _llm import chat, replay_or_run

SCHEMA = {"type": "object", "properties": {
    "destination": {"type": ["string", "null"], "description": "目的地城市，消息里没提就填 null"},
    "level": {"type": "string", "enum": ["经济", "标准", "宽裕"]},
    "needs": {"type": "array", "items": {"type": "string"}},
    "depart_after": {"type": ["string", "null"], "description": "最早出发时间，格式 HH:MM，没提就填 null"}},
    "required": ["destination", "level", "needs", "depart_after"], "additionalProperties": False}

RULES = ("消费档次：经济 = 明确要便宜或者说预算紧；宽裕 = 明确说不在乎钱、要住好的；其余都是标准。"
         "消息里没提到的字段填 null，不要猜。")
SYSTEM = "你是出行助手，把用户的消息整理成订单草稿。" + RULES
PROMPT_ONLY = (SYSTEM + "只输出 JSON，不要输出其他内容。字段：destination（字符串或 null）、level（经济/标准/宽裕）、"
               "needs（字符串数组）、depart_after（HH:MM 或 null）。")

MESSAGES = {
    "M1": ("这周六去成都，早上 08:00 以后的航班都行，要最便宜的，这个月手头紧！！",
           {"destination": "成都", "level": "经济", "depart_after": "08:00"}),
    "M2": ("下个月想带爸妈去西安玩几天，住得舒服点，钱不是问题，不急",
           {"destination": "西安", "level": "宽裕", "depart_after": None}),
    "M3": ("周五去昆明出差，下午 14:00 以后出发，酒店正常的就行",
           {"destination": "昆明", "level": "标准", "depart_after": "14:00"}),
    "M4": ("想找个周末出去走走，还没想好去哪，大概 9 点半以后出发吧",
           {"destination": None, "level": "标准", "depart_after": "09:30"}),
}
TOOL = {"type": "function", "function": {"name": "create_draft", "description": "创建一张订单草稿", "parameters": SCHEMA}}


def validate(text):
    """返回 (对象或 None, 问题列表)。"""
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None, ["不是合法 JSON"]
    problems = []
    if not isinstance(obj, dict):
        return None, ["顶层不是对象"]
    for k in SCHEMA["required"]:
        if k not in obj:
            problems.append(f"缺字段 {k}")
    for k in obj:
        if k not in SCHEMA["properties"]:
            problems.append(f"多了字段 {k}")
    if "level" in obj and obj["level"] not in ("经济", "标准", "宽裕"):
        problems.append(f"level={obj['level']!r} 不在 经济/标准/宽裕 里")
    if "destination" in obj and not (obj["destination"] is None or isinstance(obj["destination"], str)):
        problems.append("destination 类型不对")
    if "needs" in obj and not (isinstance(obj["needs"], list) and all(isinstance(x, str) for x in obj["needs"])):
        problems.append("needs 不是字符串数组")
    t = obj.get("depart_after")
    if t is not None and not (isinstance(t, str) and re.fullmatch(r"\d{2}:\d{2}", t)):
        problems.append(f"depart_after={t!r} 不是 HH:MM")
    return obj, problems


def call(mode, msg, seed):
    if mode in ("A", "A+"):
        msgs = [{"role": "system", "content": PROMPT_ONLY}, {"role": "user", "content": msg}]
        r = chat(msgs, seed=seed)
        text, retried = r["text"], False
        obj, problems = validate(text)
        if mode == "A+" and problems:                      # 校验失败：把问题发回去，让它改一次
            retried = True
            msgs += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "你的输出有问题：" + "；".join(problems) + "。请只输出修正后的 JSON。"}]
            text = chat(msgs, seed=seed)["text"]
        return text, retried
    if mode == "B":
        return chat([{"role": "system", "content": PROMPT_ONLY}, {"role": "user", "content": msg}],
                    response_format={"type": "json_object"}, seed=seed)["text"], False
    if mode == "C":
        return chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": msg}],
                    response_format={"type": "json_schema", "json_schema": {"name": "draft", "schema": SCHEMA, "strict": True}},
                    seed=seed)["text"], False
    r = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": msg}], tools=[TOOL],
             tool_choice={"type": "function", "function": {"name": "create_draft"}}, seed=seed)
    return (r["tool_calls"][0]["function"]["arguments"] if r["tool_calls"] else r["text"]), False


def run():
    out = {}
    for mode in ("A", "A+", "B", "C", "D"):
        out[mode] = []
        for mid, (msg, gold) in MESSAGES.items():
            for seed in range(5):
                try:
                    text, retried = call(mode, msg, seed)
                except urllib.error.HTTPError as e:
                    text, retried = f"HTTP {e.code}: {e.read().decode()[:200]}", False
                obj, problems = validate(text)
                out[mode].append({"msg": mid, "text": text[:300], "retried": retried, "problems": problems,
                                  "correct": {k: (obj or {}).get(k, "缺") == v for k, v in gold.items()} if obj else None})
    return out


r = replay_or_run("u06_structured", run)
labels = {"A": "A  只靠提示词", "A+": "A+ 提示词 + 校验失败重试一次", "B": "B  JSON 模式", "C": "C  JSON Schema 严格模式",
          "D": "D  强制工具调用"}
print(f"{'做法':<26}{'合法 JSON':>10}{'符合 schema':>12}{'档次对':>10}{'目的地对':>9}{'时间对':>8}")
for mode, runs in r.items():
    if mode == "_meta":
        continue
    parsed = [x for x in runs if x["correct"] is not None]
    ok = [x for x in parsed if not x["problems"]]
    def right(k):
        return sum(1 for x in parsed if x["correct"][k])
    print(f"{labels[mode]:<26}{len(parsed):>7}/20{len(ok):>9}/20{right('level'):>9}/20{right('destination'):>7}/20{right('depart_after'):>6}/20")
for mode in ("A", "B", "C", "D"):
    probs = [p for x in r[mode] for p in x["problems"]]
    if probs:
        print(f"\n{labels[mode]} 的问题（取前 4 条）：{probs[:4]}")
        bad = next(x["text"] for x in r[mode] if x["problems"])
        print(f"    原样输出：{bad[:160]!r}")
wrong_m4 = [x["text"][:120] for m in ("C", "D") for x in r[m] if x["msg"] == "M4" and x["correct"] and not x["correct"]["destination"]]
if wrong_m4:
    print("\nM4（消息里没有目的地）在 C、D 里目的地填错的样子：", wrong_m4[:2])
retried = [x for x in r["A+"] if x["retried"]]
print(f"\nA+ 里触发重试 {len(retried)} 次，重试后符合 schema {sum(not x['problems'] for x in retried)} 次")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
