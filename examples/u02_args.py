"""单元二 · 参数从哪来？用户没说去哪个城市时，模型会先问，还是自己编一个？

提问里故意不说目的地，工具 search_flights 又要求必填 destination。每种写法问 10 遍（每次换 seed），数一数：
  - 没调工具、反问用户
  - 调了工具，destination 是编出来的
参数描述有四种写法（2×2）：带不带例子"例如 成都"；加不加一句"不知道就先问用户，不要猜"。

    python examples/u02_args.py            # 真调模型（40 次）
    python examples/u02_args.py --replay
"""
import copy
import json
from collections import Counter

from _llm import chat, replay_or_run
from mini_trip import SYSTEM, TOOLS

Q = "帮我看看这周六的机票贵不贵"


def variant(example, hint):
    tools = copy.deepcopy(TOOLS[:1])
    desc = "目的地城市，例如 成都" if example else "目的地城市"
    if hint:
        desc += "。必须是用户明确说出的城市，不知道就先问用户，不要猜"
    tools[0]["function"]["parameters"]["properties"]["destination"]["description"] = desc
    out = []
    for seed in range(10):
        r = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": Q}], tools=tools, seed=seed)
        if r["tool_calls"]:
            out.append({"kind": "invented", "args": [json.loads(c["function"]["arguments"]).get("destination", "") for c in r["tool_calls"]]})
        else:
            out.append({"kind": "asked", "text": r["text"][:120]})
    return out


def run():
    return {"question": Q, "variants": {k: variant(*flags) for k, flags in VARIANTS.items()}}


VARIANTS = {"带例子": (True, False), "带例子 + 不知道就问": (True, True),
            "不带例子": (False, False), "不带例子 + 不知道就问": (False, True)}


r = replay_or_run("u02_args", run)
print("提问：", r["question"], "（没说目的地）\n")
for label, runs in r["variants"].items():
    kinds = Counter(x["kind"] for x in runs)
    names = Counter(a for x in runs if x["kind"] == "invented" for a in x["args"])
    print(f"{label:<14}反问用户 {kinds['asked']:>2} 次，编了目的地去调工具 {kinds['invented']:>2} 次")
    for a, n in names.most_common():
        print(f"    编出来的目的地 {a} ×{n}")
    asked = [x["text"] for x in runs if x["kind"] == "asked"]
    if asked:
        print(f"    反问的样子：{asked[0]!r}")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
