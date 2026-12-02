"""单元十四 · 把题写清楚：预算题那句“预算不够就算了”换个说法，答错会少多少？

评测集里 4 条预算题（C05～C08）的原话是“最好上午到，预算不够就算了”。这句话至少有三种读法：
预算不够就别要求上午到（造题时的意思）；预算不够就别管预算了；预算不够这趟就不去了。
这里只改这一句，换成“上午到最好，但预算优先：预算不够就别要求上午到”，其余一个字不动，
两种说法各跑 5 遍，比答对几次、答错时推荐了什么。

只比措辞，所以每个模型上两种说法各跑一组就够了。这里用两个模型：deepseek-v4.1-flash-1017 和 qwen3.8-omni-flash，
都和书里其他实验的 qwen-plus 不是同一个模型，数字不要和单元十三直接比。

    python examples/u14_wording.py            # 真调模型（80 次 Agent 运行）
    python examples/u14_wording.py --replay
"""
from concurrent.futures import ThreadPoolExecutor

from _llm import replay_or_run
from mini_agent import run_agent
from mini_eval import CASES, SYSTEM, TOOLS, make_execute
from mini_trip import verdict

MODELS = ("deepseek-v4.1-flash-1017", "qwen3.8-omni-flash")
OLD = "最好上午到，预算不够就算了"
NEW = "上午到最好，但预算优先：预算不够就别要求上午到"
RUNS = 5
BUDGET = [c for c in CASES if c["kind"] == "BUDGET"]
NAMES = {"old": "原来的说法", "new": "改清楚的说法"}


def question(case, wording):
    if wording == "old":
        return case["question"]
    q = case["question"].replace(OLD, NEW)
    assert q != case["question"], case["id"]
    return q


def one(model, case, wording, k):
    a = run_agent(question(case, wording), SYSTEM, TOOLS, make_execute(case), max_turns=10, seed=k, model=model)
    pred = verdict(a["answer"])
    return {"model": model, "case": case["id"], "level": case["level"], "wording": wording, "k": k, "pred": pred,
            "correct": pred == case["gold"], "answer": (a["answer"] or "")[-300:], "turns": len(a["trace"]),
            "tokens": sum(t["prompt_tokens"] + t["completion_tokens"] for t in a["trace"])}


def run():
    jobs = [(m, c, w, k) for m in MODELS for c in BUDGET for w in NAMES for k in range(RUNS)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = list(pool.map(lambda j: one(*j), jobs))
    return {"models": MODELS, "old": OLD, "new": NEW, "runs": runs}


def kind_of_wrong(case, pred):
    """答错的推荐分三类：没推荐 / 上午到但超预算的航班 / 其他（酒店编号、别的航班）。"""
    if pred in (None, "UNKNOWN"):
        return "没推荐（说预算内没有方案）"
    num, code = int(case["gold"][-4:]), case["gold"][:-4]
    if pred in (f"{code}{num - 2}", f"{code}{num + 2}"):         # 上午到的两班都超了预算
        return "上午到、但超预算的航班"
    return "其他"


if __name__ == "__main__":
    r = replay_or_run("u14_wording", run)
    by_id = {c["id"]: c for c in BUDGET}
    print(f"只改一句话：“{r['old']}” → “{r['new']}”")
    for m in r["models"]:
        print(f"\n=== {m}")
        for w, name in NAMES.items():
            xs = [x for x in r["runs"] if x["model"] == m and x["wording"] == w]
            per_case = "  ".join(f"{c['id']} {sum(x['correct'] for x in xs if x['case'] == c['id'])}/{RUNS}" for c in BUDGET)
            print(f"{name}：答对 {sum(x['correct'] for x in xs)}/{len(xs)}（{per_case}）")
            wrong = {}
            for x in xs:
                if not x["correct"]:
                    k = kind_of_wrong(by_id[x["case"]], x["pred"])
                    wrong[k] = wrong.get(k, 0) + 1
            print(f"    答错的 {sum(wrong.values())} 次：{wrong}")
            print(f"    每次运行平均 {sum(x['tokens'] for x in xs) / len(xs):,.0f} token")
        old_wrong = next((x for x in r["runs"] if x["model"] == m and x["wording"] == "old" and not x["correct"]), None)
        if old_wrong:
            print(f"  原来的说法下答错的一份（{old_wrong['case']}）结尾：{old_wrong['answer'][-200:]!r}")
    print(f"\n模型 {'、'.join(r['models'])}，{r['_meta']['date']} 实测")
