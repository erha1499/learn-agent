"""单元十四 · 上下文不共享：两个 Agent 各写一半行程单，会不会对不上？

S4（厦门，周六下雨就改周日）的行程单分两部分：“航班推荐”由一个带工具的规划 Agent 写，“当天安排”由另一个 Agent 写。
三种分工，每种 5 遍（每遍的规划结果相同，只换写安排的方式）：
  A. 并行、不共享：写安排的 Agent 只看到用户的原话，用不传递规划结果模拟并行，不测耗时
  B. 顺序、共享：写安排的 Agent 拿到规划 Agent 的完整分析再写
  C. 并行 + 评审：先按 A 写，再让一个评审检查“当天安排是否和推荐的出行日期一致”，不一致就把分析交给写安排的 Agent 重写
程序检查安排是否“对得上”：写的是周日（12-20），并且没有把条目花在周六或者“万一下雨”上。
判定在打印时按录下的原文重新计算，改了规则直接 --replay 就能看到新结果。

    python examples/u14_shared_context.py            # 真调模型（约 50 次）
    python examples/u14_shared_context.py --replay
"""
import json
import re

from _llm import chat, replay_or_run
from mini_agent import run_agent
from mini_trip import SCENARIOS, SYSTEM, TOOLS, execute, verdict

S = SCENARIOS["S4"]
WRITER = ("你是出行助手，负责写行程单里的“当天安排”部分：最多 3 条，每条一句话，写清是哪一天、几点、做什么。只输出安排。"
          "今天是 2026-12-14（星期一），这周六是 2026-12-19，周日是 2026-12-20。")
REVIEWER = ("你是行程单的评审。检查“当天安排”写的日期，是否和“航班推荐”里定下的出行日期一致。"
            '只输出 JSON：{"consistent": true 或 false, "reason": "一句话"}')
SUNDAY = re.compile(r"周日|星期日|星期天|12-20|12月20日|12 月 20 日")
OTHER = re.compile(r"周六|星期六|12-19|12月19日|12 月 19 日|下雨的话|如果下雨|若下雨|如遇雨|雨天|带伞|改期")


def targeted(text):
    return bool(SUNDAY.search(text)) and not OTHER.search(text)


def write(content, seed):
    return chat([{"role": "system", "content": WRITER}, {"role": "user", "content": content}], seed=seed)["text"].strip()


def run():
    out = {"A": [], "B": [], "C": []}
    for seed in range(5):
        a = run_agent(S["question"], SYSTEM, TOOLS, execute, seed=seed)
        analysis = a["answer"]
        plan = {"pred": verdict(analysis), "tokens": sum(t["prompt_tokens"] + t["completion_tokens"] for t in a["trace"])}
        alone = write(f"用户的需求：{S['question']}", seed)
        shared = write(f"用户的需求：{S['question']}\n\n规划 Agent 的航班推荐：\n{analysis}", seed)
        out["A"].append({**plan, "plan_text": alone, "targeted": targeted(alone)})
        out["B"].append({**plan, "plan_text": shared, "targeted": targeted(shared)})
        rv = chat([{"role": "system", "content": REVIEWER},
                   {"role": "user", "content": f"航班推荐：\n{analysis}\n\n当天安排：\n{alone}"}],
                  response_format={"type": "json_object"}, seed=seed)["text"]
        try:
            verdict_rv = json.loads(rv)
        except json.JSONDecodeError:
            verdict_rv = {"consistent": True, "reason": "评审输出无法解析"}
        final = alone
        if not verdict_rv.get("consistent", True):
            final = write(f"用户的需求：{S['question']}\n\n规划 Agent 的航班推荐：\n{analysis}\n\n"
                          f"你之前写的安排被评审退回：{verdict_rv.get('reason')}。请重写。", seed)
        out["C"].append({**plan, "review": verdict_rv, "plan_text": final, "targeted": targeted(final),
                         "first_targeted": targeted(alone)})
    return out


r = replay_or_run("u14_shared_context", run)
print("规划 Agent 推荐的航班：", [x["pred"] for x in r["A"]], "\n")
labels = {"A": "A. 并行、不共享", "B": "B. 顺序、共享", "C": "C. 并行 + 评审"}
for k in "ABC":
    runs = r[k]
    print(f"{labels[k]}：安排对得上出行日期 {sum(targeted(x['plan_text']) for x in runs)}/5")
    for x in runs:
        if not targeted(x["plan_text"]):
            print(f"    没对上：写到了 {sorted(set(m.group(0) for m in OTHER.finditer(x['plan_text']))) or '（没写日期）'}")
print("\nA 组的一份安排（第 1 遍）：\n" + r["A"][0]["plan_text"][:240])
c = r["C"]
first = [targeted(x["plan_text"]) for x in r["A"]]          # C 组评审前的安排，就是同一遍 A 组的安排
rejected = [not x["review"].get("consistent", True) for x in c]
print(f"\nC 组：评审退回 {sum(rejected)}/5 次；评审前没对上的 {first.count(False)} 次全被退回："
      f"{all(rej for rej, ok in zip(rejected, first) if not ok)}；退回理由（第 1 遍）：{c[0]['review'].get('reason')}")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
