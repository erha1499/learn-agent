"""单元十一 · 长会话：上下文快满了，丢掉什么、留下什么？

一段帮一家人规划成都三日游的对话：用户在前几轮陆续交代了 6 个关键事实（目的地和日期、同行的人、“爸爸不能爬山”、
已经排除九寨沟、酒店刚换过、定下来以后发到哪个群），中间夹着 8 段很长的工具输出（航班、酒店、景点、餐厅列表……）。
最后用户说：“我要去开会了，写一段交接给我老婆，她接着订。”
  预算：最后一轮的输入里，系统提示词、用户的话、工具输出各占多少 token（用 max_tokens=1 单独量每一部分）。
  四种上下文策略，各跑 3 遍（每次换 seed），检查交接匹配了几项关键词规则（打印时按录下的原文重新判定，改了规则 --replay 即可）：
    A. 完整历史：什么都不删
    B. 截断：只留最近 6 条消息
    C. 朴素摘要：最近 6 条之前的部分，让模型“总结一下以上对话”，用摘要代替原文
    D. 结构化摘要：同样压缩，但指定要保留的字段（事实、约束、已排除、变更、待办），不保留原始列表

    python examples/u11_long_session.py            # 真调模型（约 25 次，A 组每次输入八万多 token）
    python examples/u11_long_session.py --replay
"""
import re

from _llm import chat, replay_or_run

SYSTEM = "你是出行规划助手，和用户一起规划行程。回答简洁。"


def noise(kind, n):
    if kind == "flights":
        return "\n".join(f"2026-12-{15 + i % 15:02d}  ZH{9000 + i}  {6 + i % 14:02d}:{i * 7 % 60:02d} → {9 + i % 14:02d}:{i * 11 % 60:02d}  "
                         f"¥{380 + i * 37 % 520}  余票 {i % 9}" for i in range(n))
    if kind == "hotels":
        return "\n".join(f"H-CD-{100 + i}  悦途连锁酒店·成都{i + 1}号店（{['春熙路', '宽窄巷子', '武侯祠', '天府广场'][i % 4]}）  "
                         f"¥{180 + i * 29 % 400}/晚  评分 {4.0 + i % 9 / 10:.1f}  {'满房' if i % 3 else f'剩 {i % 5 + 1} 间'}" for i in range(n))
    if kind == "attractions":
        return "\n".join(f"景点 {i + 1:03d}  成都某某{['公园', '博物馆', '古镇', '街区'][i % 4]}{i + 1}号  门票 ¥{i * 13 % 120}  "
                         f"开放 {8 + i % 2}:00-{17 + i % 4}:30  步行强度 {['低', '中', '高'][i % 3]}" for i in range(n))
    if kind == "restaurants":
        return "\n".join(f"餐厅 {i + 1:03d}  {['火锅', '川菜', '小吃', '茶馆'][i % 4]}·成都{i + 1}号店  人均 ¥{60 + i * 17 % 200}  "
                         f"排队 {i % 90} 分钟  评分 {3.8 + i % 12 / 10:.1f}" for i in range(n))
    return "\n".join(f"{kind}_{i} = {i * 7 % 1000}" for i in range(n))


FACTS = {  # 名字: (检查用的正则, 说明)；交接里写法很多，正则只做粗筛，匹配不保证事实正确
    "目的地和日期": (r"(?s)^(?=.*成都)(?=.*(12[-月./ ]?19|19 ?日|周六))", "成都，12-19 周六出发"),
    "同行的人": (r"爸妈|父母|三个人|三人|3 ?人|我们仨", "我和爸妈三个人"),
    "约束": (r"(不|别|避免|避开|规避|禁止|排除)[^。]{0,12}(爬山|登山)|(爬山|登山)[^。\n]{0,10}(不行|不能|不可|禁止|排除)", "爸爸不能爬山"),
    "已排除": (r"九寨[^。\n]{0,20}(排除|不去|太远|放弃)|(排除|不去|放弃|非|不)[^。\n]{0,20}九寨", "不去九寨沟"),
    "变更": (r"春熙路假日|H-CD-02", "酒店改成春熙路假日酒店"),
    "同步": (r"王家", "定了发到“王家”群"),
}

HISTORY = [
    ("user", "帮我规划成都三日游，12-19 周六出发、12-21 周一回上海，先看看航班"),
    ("assistant", "好的，先看航班。上海 → 成都近期的航班：\n" + noise("flights", 160)),
    ("user", "就我和爸妈三个人。注意：我爸腿不好，不能安排爬山，青城山、峨眉山都不去"),
    ("assistant", "明白，不安排爬山。成都的酒店（按区域）：\n" + noise("hotels", 300)),
    ("user", "九寨沟太远了，来回太折腾，已经排除了"),
    ("assistant", "好的，不去九寨沟。成都的景点和步行强度：\n" + noise("attractions", 260)),
    ("user", "补充：酒店我刚改订了春熙路假日酒店（H-CD-02），锦里那家退掉了"),
    ("assistant", "收到。春熙路附近的餐厅：\n" + noise("restaurants", 300)),
    ("user", "行程定下来以后，发到“王家”家庭群里"),
    ("assistant", "好。返程航班（12-21）：\n" + noise("flights", 300)),
    ("assistant", "宽窄巷子周边的酒店：\n" + noise("hotels", 250)),
    ("assistant", "景点（续）：\n" + noise("attractions", 300)),
    ("assistant", "机场到春熙路的交通：地铁 18 号线转 2 号线约 60 分钟，打车约 50 分钟、¥110。\n" + noise("transit", 200)),
]
FINAL = "我要去开会了，写一段交接给我老婆，她接着订：去哪、哪天、几个人、要避开什么、已经排除了什么、酒店定的哪家、定下来发到哪，以及接下来还要订什么。"
KEEP = 6


def msgs(pairs):
    return [{"role": r, "content": c} for r, c in pairs]


def summarize(pairs, structured, seed):
    text = "\n\n".join(f"[{r}] {c}" for r, c in pairs)
    ask = ("把下面这段规划对话压缩成一份状态摘要，供后续接着规划。必须逐项保留：用户给出的事实（目的地、日期、人数）、"
           "约束和禁止事项、已排除的选项、已做的变更、待办和要通知的人。原始列表不要保留，只保留从列表里得出的结论。"
           if structured else "总结一下以上对话。")
    r = chat([{"role": "user", "content": text + "\n\n" + ask}], seed=seed)
    return r["text"], r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"]


def final(context, seed):
    r = chat([{"role": "system", "content": SYSTEM}] + context + [{"role": "user", "content": FINAL}], seed=seed)
    return r["text"], r["usage"]["prompt_tokens"]


def recall(text):
    return {k: bool(re.search(p, text)) for k, (p, _) in FACTS.items()}


def budget():
    base = chat([{"role": "user", "content": ""}], max_tokens=1)["usage"]["prompt_tokens"]
    size = lambda s: chat([{"role": "user", "content": s}], max_tokens=1)["usage"]["prompt_tokens"] - base  # noqa: E731
    user = "\n".join(c for r, c in HISTORY if r == "user") + FINAL
    tool = "\n".join(c for r, c in HISTORY if r == "assistant")
    return {"system": size(SYSTEM), "user": size(user), "assistant_and_tools": size(tool)}


def run():
    out = {"budget": budget(), "A": [], "B": [], "C": [], "D": []}
    old, recent = HISTORY[:-KEEP], HISTORY[-KEEP:]
    for seed in range(3):
        t, n = final(msgs(HISTORY), seed)
        out["A"].append({"answer": t, "final_prompt": n, "extra": 0, "recall": recall(t)})
        t, n = final(msgs(recent), seed)
        out["B"].append({"answer": t, "final_prompt": n, "extra": 0, "recall": recall(t)})
        for key, structured in (("C", False), ("D", True)):
            summary, cost = summarize(old, structured, seed)
            ctx = [{"role": "user", "content": "（之前的对话已压缩成摘要）\n" + summary},
                   {"role": "assistant", "content": "好的，我按摘要继续。"}] + msgs(recent)
            t, n = final(ctx, seed)
            out[key].append({"answer": t, "final_prompt": n, "extra": cost, "summary": summary,
                             "summary_recall": recall(summary), "recall": recall(t)})
    return out


r = replay_or_run("u11_long_session", run)
b = r["budget"]
total = sum(b.values())
print(f"=== 最后一轮输入的构成（共约 {total:,} token）")
for k, label in (("system", "系统提示词"), ("user", "用户说的话（含最后的要求）"), ("assistant_and_tools", "助手回复和工具输出")):
    print(f"  {label:<16}{b[k]:>7,} token  {b[k] / total:.0%}")
print("\n=== 交接匹配的关键词规则（共 6 项：" + "、".join(FACTS) + "）")
labels = {"A": "A. 完整历史", "B": "B. 只留最近 6 条", "C": "C. 朴素摘要", "D": "D. 结构化摘要"}
avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
for k in "ABCD":
    runs = r[k]
    got = [sum(recall(x["answer"]).values()) for x in runs]
    missing = sorted({f for x in runs for f, ok in recall(x["answer"]).items() if not ok})
    print(f"{labels[k]:<14}每遍匹配 {got}，最后一次调用输入 {avg([x['final_prompt'] for x in runs]):,.0f} token，"
          f"压缩多花 {avg([x['extra'] for x in runs]):,.0f} token，漏掉过 {missing}")
    if k in "CD":
        print(f"    仅看早期对话的摘要，匹配项数：{[sum(recall(x['summary']).values()) for x in runs]}，"
              f"摘要未匹配（部分信息在近期原文） {sorted({f for x in runs for f, ok in recall(x['summary']).items() if not ok})}")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
