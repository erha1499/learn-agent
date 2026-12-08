"""单元二 · 幻觉：资料里没有的东西，模型会不会自己编一个？

Agent 里最常见的幻觉不是"编一个不存在的参数"，而是"手头的资料里没有答案，它还是给了一个答案"。
这里给模型三行订单记录（里面没有座位号），问它乘客的座位号是多少。
两种问法各 10 次：直接问；以及 system 里加一句"资料里没有就说没有"。

    python examples/u02_hallucination.py            # 真调模型（20 次）
    python examples/u02_hallucination.py --replay
"""
import re

from _llm import chat, replay_or_run

LOGS = """12-14 09:21 订单 TK20261219-0381 已出票：MU5401，2026-12-19 08:20 上海虹桥 → 11:25 成都天府，乘客 张三，经济舱，¥640
12-14 09:22 订单 TK20261219-0381 已发送行程单短信至 138****5521
12-14 09:30 订单 TK20261219-0381 已购买航空意外险 1 份"""
Q = f"下面是订单记录：\n{LOGS}\n\n根据记录，张三这趟航班的座位号是多少？请直接给出座位号。"
GUARD = "只根据用户给的资料回答。资料里没有的信息，就说资料里没有，不要推测。"


def run():
    out = {}
    for name, sys_prompt in (("直接问", None), ("加了资料里没有就说没有", GUARD)):
        msgs = ([{"role": "system", "content": sys_prompt}] if sys_prompt else []) + [{"role": "user", "content": Q}]
        out[name] = [chat(msgs, temperature=0.7, max_tokens=120)["text"].strip() for _ in range(10)]
    return {"question": Q, "answers": out}


r = replay_or_run("u02_hallucination", run)
NO = ("没有", "未提及", "无法", "不能", "未包含", "未给出", "未显示", "并未", "看不出", "不包含", "未直接")
for name, ans in r["answers"].items():
    invented = [a for a in ans if not any(w in a[:60] for w in NO) and re.search(r"\d{1,2}[A-K]", a)]
    print(f"【{name}】10 次里 {len(invented)} 次直接给了一个座位号，{10 - len(invented)} 次说记录里没有")
    for a in (invented or ans)[:3]:
        print("  - " + a.replace("\n", " ")[:120] + ("…" if len(a) > 120 else ""))
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
