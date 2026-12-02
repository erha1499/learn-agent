"""单元六 · 缓存里存的到底是什么？没命中完整的前缀时，能退回去命中一段更短的吗？

一次 Agent 调用的输入：工具定义（3 个）、系统提示词（规则 + 出行手册，约三千多 token）、用户的问题、
一次酒店查询和它的结果（70 家酒店，约三千 token）、最后一句追问。

显式缓存打两个标记：M1 在系统提示词上，M2 在工具结果上。每个情形先发一遍“原样”的请求建好缓存，
等 2 秒，再发一遍改过的请求，看第二次命中了多少 token（usage.prompt_tokens_details.cached_tokens）。
每个情形换一个新的会话号写在系统提示词开头，互相不会命中对方留下的缓存。

  原样再发一遍            什么都不改
  只改最后的追问          M2 之后的内容变了
  改了工具结果里的一个数   M2 所在的块变了，M1 之前没变
  同上，但只打 M2 一个标记
  只换 temperature 和 max_tokens（不进提示词的参数）
  系统提示词末尾改一个字
  一个工具描述末尾加句号
  工具参数的 JSON 键换了顺序（意思完全一样）
  工具列表换了顺序

再看隐式缓存（不打标记，系统自己找公共前缀）：原样再发、只改最后的追问、只改一个工具描述，各试 3 次。

    python examples/u06_cache_prefix.py            # 真调模型（约 38 次，每次只输出几个字）
    python examples/u06_cache_prefix.py --replay
"""
import copy
import os
import time
import uuid

from _llm import chat, replay_or_run
from mini_trip import TOOLS, execute_all_hotels

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mini_skills")
MANUALS = "\n\n".join(open(os.path.join(DIR, n, "SKILL.md"), encoding="utf-8").read() for n in sorted(os.listdir(DIR)))
RULES = "你是出行规划助手。先用工具查清楚再推荐，不要凭印象。推荐必须引用证据编号。\n\n出行手册：\n\n"
LOG = "\n".join(execute_all_hotels("search_hotels", {"city": "大理", "date": "2026-12-19"}).split("\n")[:71])
QUESTION = "根据以上结果，推荐哪一家？一句话。"


def request(salt, marks=("M1", "M2"), system_tail="", log=LOG, question=QUESTION, tools=None):
    """拼一次请求的 messages 和 tools。marks 为空就是隐式缓存。"""
    sys_block = {"type": "text", "text": f"（会话 {salt}）" + RULES + MANUALS * 2 + system_tail}
    log_block = {"type": "text", "text": log}
    if "M1" in marks:
        sys_block["cache_control"] = {"type": "ephemeral"}
    if "M2" in marks:
        log_block["cache_control"] = {"type": "ephemeral"}
    explicit = bool(marks)
    messages = [
        {"role": "system", "content": [sys_block] if explicit else sys_block["text"]},
        {"role": "user", "content": "这周六在大理古城住一晚，帮我找一家还有房、200 元以内的酒店"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function", "function": {
            "name": "search_hotels", "arguments": "{\"city\": \"大理\", \"date\": \"2026-12-19\"}"}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": [log_block] if explicit else log},
        {"role": "user", "content": question},
    ]
    return messages, tools or TOOLS


def tool_desc_changed():
    t = copy.deepcopy(TOOLS)
    t[2]["function"]["description"] += "。"
    return t


def tool_keys_reordered():
    """每个工具的参数说明：键的顺序倒过来写，内容一个字不改。"""
    t = copy.deepcopy(TOOLS)
    for x in t:
        p = x["function"]["parameters"]
        x["function"]["parameters"] = {k: p[k] for k in reversed(list(p))}
    return t


def send(messages, tools, **params):
    u = chat(messages, tools=tools, **{"max_tokens": 20, **params})["usage"]
    d = u.get("prompt_tokens_details") or {}
    return {"prompt": u["prompt_tokens"], "cached": d.get("cached_tokens", 0) or 0,
            "created": d.get("cache_creation_input_tokens", 0) or 0}


# 每个情形：原样请求的参数、改过的请求的参数（传给 request），以及改过的请求额外的调用参数
CASES = [
    ("same", "原样再发一遍", {}, {}, {}),
    ("question", "只改最后的追问", {}, {"question": "所以推荐哪家？只回答编号。"}, {}),
    ("log", "改了工具结果里的一个数", {}, {"log": LOG.replace("¥188/晚", "¥189/晚")}, {}),
    ("log_m2_only", "同上，但只打 M2 一个标记", {"marks": ("M2",)}, {"marks": ("M2",), "log": LOG.replace("¥188/晚", "¥189/晚")}, {}),
    ("params", "只换 temperature 和 max_tokens", {}, {}, {"temperature": 0.7, "max_tokens": 30}),
    ("system", "系统提示词末尾改一个字", {"system_tail": "。"}, {"system_tail": "！"}, {}),
    ("tool_desc", "一个工具描述末尾加句号", {}, {"tools": "desc"}, {}),
    ("tool_keys", "工具参数的 JSON 键换了顺序", {}, {"tools": "keys"}, {}),
    ("tool_order", "工具列表换了顺序", {}, {"tools": "order"}, {}),
]
IMPLICIT = [
    ("implicit_same", "隐式缓存：原样再发一遍", {}),
    ("implicit_question", "隐式缓存：只改最后的追问", {"question": "所以推荐哪家？只回答编号。"}),
    ("implicit_tool_desc", "隐式缓存：一个工具描述末尾加句号", {"tools": "desc"}),
]
TOOLSETS = {"desc": tool_desc_changed, "keys": tool_keys_reordered, "order": lambda: list(reversed(TOOLS))}


def build(salt, kw):
    kw = dict(kw)
    if "tools" in kw:
        kw["tools"] = TOOLSETS[kw["tools"]]()
    return request(salt, **kw)


def run():
    out = {"explicit": {}, "implicit": {}}
    for key, _, warm_kw, changed_kw, params in CASES:
        salt = uuid.uuid4().hex[:8]
        warm = send(*build(salt, warm_kw))
        time.sleep(2)
        changed = send(*build(salt, changed_kw), **params)
        out["explicit"][key] = {"warm": warm, "changed": changed}
        time.sleep(1)
    for key, _, changed_kw in IMPLICIT:
        out["implicit"][key] = []
        for _ in range(3):
            salt = uuid.uuid4().hex[:8]
            warm = send(*build(salt, {"marks": ()}))
            time.sleep(2)
            changed = send(*build(salt, {"marks": (), **changed_kw}))
            out["implicit"][key].append({"warm": warm, "changed": changed})
            time.sleep(1)
    # 量一下各段有多长：只到系统提示词为止的请求、到工具结果为止的请求，各多少 token
    salt = uuid.uuid4().hex[:8]
    msgs, tools = request(salt, marks=())
    out["sizes"] = {"tools_and_system": send(msgs[:1] + [{"role": "user", "content": "好"}], tools)["prompt"],
                    "all": send(msgs, tools)["prompt"]}
    return out


r = replay_or_run("u06_cache_prefix", run)
s = r["sizes"]
print(f"整个请求约 {s['all']:,} token；其中工具定义加系统提示词约 {s['tools_and_system']:,} token\n")
print("显式缓存，两个标记：M1 在系统提示词上，M2 在工具结果上。第一次建缓存，第二次改一处再发：")
for key, label, *_ in CASES:
    w, c = r["explicit"][key]["warm"], r["explicit"][key]["changed"]
    print(f"  {label:<22} 第二次命中 {c['cached']:>5,} / {c['prompt']:,}，新建 {c['created']:>5,}")
print("\n隐式缓存（不打标记），各试 3 次，第二次命中多少：")
for key, label, _ in IMPLICIT:
    hits = "、".join(f"{x['changed']['cached']:,}/{x['changed']['prompt']:,}" for x in r["implicit"][key])
    print(f"  {label:<20} {hits}")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
