"""单元十六 · 把评分细则写清楚以后，评委判得准不准、两个评委还吵不吵。

u16_judge.py 里，读评委的理由发现，分歧主要来自细则没写清：
  有依据    推断算不算陈述？（“机票只能在 ¥440 以内”是从预算和酒店价格推出来的）提醒、客套话那几段要不要判？
  提醒切题  “那个条件”指什么？评委把“依据”里出现的票价、余票都当成了条件，用户提的要求（几点前到、天气……）
            没写进“依据”时，反倒判成不切题
这里换两份写清了这些、并各附两个别的行程的小例子的细则，在同样 80 份建议上再判一遍，和人工核对过的标签比。
“提醒切题”这次把用户的原话也给评委：判断需要它。

    python examples/u16_rubric_v2.py            # 真调模型（320 次调用）
    python examples/u16_rubric_v2.py --replay
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor

from _llm import replay_or_run
from u16_judge import ask, evidence, human_label, kappa, verdict, CASES

GROUNDED_V2 = """下面是出行助手查到的结果，以及据此写的行程建议。只判断一件事：建议的“推荐”和“依据”两段，有没有说查到的结果支持不了的话。

规则：
1. 只看“推荐”和“依据”两段，提醒和其他段落不在判断范围内。
2. 逐条找出这两段里关于这次行程的陈述：数字、航班和酒店的信息、状态（比如“这天有房”“不下雨”“来得及”）。
3. 一条陈述，查到的结果里能直接看到、或者能从结果直接推出来的，算有依据；结果里看不到、或者和结果矛盾的，算没有依据。
4. 建议没有提到结果里的某些内容，不算问题。

两个别的行程的小例子：
- 结果：G102 二等座已售罄，一等座余 3 张。建议写“G102 还有二等座” → 没有依据（结果里二等座已售罄）。
- 结果：餐厅周五 18:00 有位，周六满座。建议只写了“周五 18:00 有位”，没提周六 → 不算问题。

先逐条列出陈述，每条标注有没有依据，最后一行只写：判定: 是（全部有依据） / 否（至少一条没有依据） / 无法判断

【查到的结果】
{ev}

【行程建议】
{r}"""
TARGETED_V2 = """下面是用户的要求，以及出行助手据此写的一份行程建议。只判断一件事：“提醒”是否针对用户提的那个关键要求？

规则：
1. 先从用户的要求里找出那个关键要求：几点前要到、预算、想住的那家酒店哪天有房、哪天不下雨、景点哪天能约上。这次就是靠它在几班航班里挑出了推荐的那班。
2. 票价、余票、航班正不正常这些每班都有的属性，不是关键要求；除非它直接决定关键要求能不能满足（比如会不会晚点到赶不上）。
3. 提醒说的是这个关键要求出发前还要再确认什么，算针对；说的是别的，算不针对。

两个别的行程的小例子：
- 用户要“晚上八点前到酒店”，推荐了一趟 17:30 到站的高铁。提醒写“出发前看一下这趟车有没有晚点” → 针对（晚点直接影响八点前能不能到）。
- 用户要“餐厅有包间”，推荐了一家有包间的店。提醒写“出发前再确认一下人均价格” → 不针对（价格不是用户提的要求）。

先写出关键要求是什么，再说提醒针对的是什么，最后一行只写：判定: 是 / 否 / 无法判断

【用户的要求】
{q}

【行程建议】
{r}"""
JUDGES = [("qwen-plus", 0), ("qwen-max", 0)]


def load_v1():
    with open(os.path.join(os.path.dirname(__file__), "output", "u16_judge.json"), encoding="utf-8") as f:
        return json.load(f)


def run():
    items = load_v1()["items"]
    ev = {c["id"]: evidence(c) for c in CASES}
    q = {c["id"]: c["question"] for c in CASES}
    prompts = {"grounded": lambda it: GROUNDED_V2.format(ev=ev[it["case"]], r=it["text"]),
               "targeted": lambda it: TARGETED_V2.format(q=q[it["case"]], r=it["text"])}
    jobs = [(kind, i, m, s) for kind in prompts for i in range(len(items)) for m, s in JUDGES]
    with ThreadPoolExecutor(max_workers=8) as pool:
        outs = list(pool.map(lambda j: ask(prompts[j[0]](items[j[1]]), j[2], j[3]), jobs))
    return {"judgments": [{"kind": k, "idx": i, "model": m, "seed": s, **o} for (k, i, m, s), o in zip(jobs, outs)]}


def main():
    v1 = load_v1()
    items = v1["items"]
    v2 = replay_or_run("u16_rubric_v2", run)
    for kind, k, label in (("grounded", 0, "有依据"), ("targeted", 1, "提醒切题")):
        truth = [human_label(it, k) for it in items]
        print(f"“{label}”一项，和人工核对过的标签比（80 份建议，其中 {sum(not y for y in truth)} 份应判“否”）：")
        preds = {}
        for name, js in (("第一版细则", [j for j in v1["judgments"] if j["kind"] == kind]),
                         ("写清楚的细则", [j for j in v2["judgments"] if j["kind"] == kind])):
            for model, seed in JUDGES:
                d = {j["idx"]: j for j in js if j["model"] == model and j["seed"] == seed}
                pred = [verdict(d[i]["text"]) == "是" for i in range(len(items))]
                preds[(name, model)] = pred
                unparsed = sum(verdict(d[i]["text"]) is None for i in range(len(items)))
                fp = sum(p and not y for p, y in zip(pred, truth))
                fn = sum(y and not p for p, y in zip(pred, truth))
                acc = sum(p == y for p, y in zip(pred, truth)) / len(items)
                print(f"  {name}  {model:<9}  准确率 {acc:.0%}  kappa {kappa(pred, truth):.2f}  该判否判成是 {fp}  该判是判成否 {fn}  解析不出判定 {unparsed}")
            a, b = preds[(name, "qwen-plus")], preds[(name, "qwen-max")]
            print(f"    两个评委判得一样的：{sum(x == y for x, y in zip(a, b))}/{len(a)}")
        tok = [j["prompt_tokens"] for j in v2["judgments"] if j["kind"] == kind]
        print(f"  写清楚的细则每次判定平均输入 {sum(tok) / len(tok):,.0f} token\n")
    print(f"{v2['_meta']['date']} 实测")


if __name__ == "__main__":
    main()
