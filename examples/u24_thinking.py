"""单元二十四 · 推理模型：打开“思考”，Agent 会更准吗？代价是多少？

qwen-plus 可以用 enable_thinking 打开思考模式：回答之前先写一段推理（reasoning_content），这段推理也按输出 token 计费。
  A. 简单题：“9.11 和 9.9 哪个大？”开关思考各问 3 遍，看思考了多少 token、多花多少时间。
  B. 出行题：信息都给在题目里，只调一次模型。3 道题，开关思考各 5 遍（每次换 seed），比答对几次、思考 token、耗时。
     D1 下午三点在国贸开会，最便宜的那班 14:35 落地首都机场：从机场到国贸要四五十分钟，赶不上，该订 13:10 到的那班
     D2 机票加酒店不超过 1000，栈桥有房的酒店最便宜 560：机票只能 440 以内，上午到的都超了，只有下午那班 430 的够
     D3 周六有雨，周日的天气服务没返回数据：周日下不下雨不知道，应答 UNKNOWN，说明缺周日的预报

    python examples/u24_thinking.py            # 真调模型（36 次，思考模式每次一两千 token）
    python examples/u24_thinking.py --replay
"""
from _llm import chat, replay_or_run
from mini_trip import verdict

SYSTEM = ("你是出行规划助手。根据给出的信息帮用户挑一班航班；信息不足以确定该订哪班时，写 UNKNOWN 并说明缺什么。"
          "回答最后一行写：推荐: <航班号或 UNKNOWN>")

CASES = {
    "D1": ("MU5103", "这周六去北京，下午三点要到国贸开会，帮我挑一班赶得上的、最便宜的。\n"
                     "周六上海虹桥 → 北京首都机场：\nMU5101  10:00 → 12:15  ¥680  余票 5\nMU5103  11:00 → 13:10  ¥560  余票 8\n"
                     "MU5105  12:30 → 14:35  ¥420  余票 12\nMU5107  13:30 → 15:40  ¥390  余票 9"),
    "D2": ("SC5203", "这周六去青岛住一晚，酒店要在栈桥，机票加住宿一共不超过 1000。最好上午到，预算不够就算了。\n"
                     "周六的酒店：栈桥青年旅舍（栈桥）¥380 满房；栈桥精品酒店（栈桥）¥560 剩 2 间；青岛南站酒店（南站）¥260 剩 5 间\n"
                     "周六上海 → 青岛：\nSC5201  07:50 → 10:40  ¥520  余票 8\nSC5205  09:30 → 12:20  ¥600  余票 4\n"
                     "SC5203  12:10 → 15:00  ¥430  余票 9\nSC5207  15:40 → 18:30  ¥470  已售罄"),
    "D3": ("UNKNOWN", "这周末去厦门上鼓浪屿走走，周六、周日挑不下雨的那天，帮我挑一班上午到的，最便宜的就行。\n"
                      "天气：周六 厦门小雨，降水概率 70%；周日 天气服务超时，没有返回数据。\n"
                      "周六上海 → 厦门：MF8502  08:00 → 09:50  ¥560  余票 10；FM9201  11:30 → 13:20  ¥480  余票 14\n"
                      "周日上海 → 厦门：MF8504  07:40 → 09:30  ¥450  余票 9；MU5573  16:20 → 18:10  ¥390  余票 12"),
}


def ask(content, thinking, seed=None):
    r = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
             enable_thinking=thinking, seed=seed)
    u = r["usage"]
    return {"answer": r["text"][-200:], "pred": verdict(r["text"]), "latency": r["latency"],
            "completion_tokens": u.get("completion_tokens", 0),
            "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)}


def run():
    simple = "9.11 和 9.9 哪个大？只回答数字"
    out = {"simple": {}, "diag": {}}
    for thinking in (False, True):
        key = "on" if thinking else "off"
        out["simple"][key] = []
        for _ in range(3):
            r = chat([{"role": "user", "content": simple}], enable_thinking=thinking)
            u = r["usage"]
            out["simple"][key].append({"answer": r["text"].strip(), "latency": r["latency"],
                                       "completion_tokens": u.get("completion_tokens", 0),
                                       "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)})
        out["diag"][key] = {cid: [ask(text, thinking, seed) for seed in range(5)] for cid, (_, text) in CASES.items()}
    return out


r = replay_or_run("u24_thinking", run)
avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
print("=== A. 简单题：9.11 和 9.9 哪个大？")
for key, label in (("off", "不思考"), ("on", "思考")):
    xs = r["simple"][key]
    print(f"{label}：回答 {[x['answer'] for x in xs]}，输出 {avg([x['completion_tokens'] for x in xs]):,.0f} token"
          f"（其中思考 {avg([x['reasoning_tokens'] for x in xs]):,.0f}），耗时 {avg([x['latency'] for x in xs]):.1f} 秒")
print("\n=== B. 出行题（各 5 遍）")
for cid, (gold, _) in CASES.items():
    for key, label in (("off", "不思考"), ("on", "思考")):
        xs = r["diag"][key][cid]
        right = sum(x["pred"] == gold for x in xs)
        print(f"{cid}（{gold}）{label}：答对 {right}/5，给出 {[x['pred'] for x in xs]}，"
              f"输出 {avg([x['completion_tokens'] for x in xs]):,.0f} token（思考 {avg([x['reasoning_tokens'] for x in xs]):,.0f}），"
              f"耗时 {avg([x['latency'] for x in xs]):.1f} 秒")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
