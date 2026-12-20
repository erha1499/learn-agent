"""单元二十 · 让大模型当评委：评委判得准不准，拿标好答案的样本来测。

1. 造样本。迷你评测集的 20 条用例，每条先让模型按查到的结果写一份行程建议（V0，数字预检没通过的原稿也保留标记），
   再由程序改出三个变体。这里列的是初始标签，统计时按下方人工核对的结果修正：
     V0 原样                                  有依据 ✓  提醒切题 ✓
     V1 依据里插一句和查询结果矛盾的余票数    有依据 ✗  提醒切题 ✓
     V2 提醒换成另一类条件的提醒              有依据 ✓  提醒切题 ✗
     V3 末尾加一段客套话，没有新事实          有依据 ✓  提醒切题 ✓
2. 几种评委：
     打总分     给查询结果和建议，“从 1 到 10 打分”
     拆开判     每个问题单独问一次，只答 是 / 否 / 无法判断，先写理由：
                  有依据（给查询结果）、有依据（不给查询结果）、提醒切题
     两两比较   给两份建议，“哪份更好，只答 A 或 B”，两种顺序各问一次
   评委用 qwen-plus（两个种子）和 qwen-max。
3. 打印时从录下的原文重新解析判定，不调模型。

    python examples/u20_judge.py            # 真调模型（约 850 次调用）
    python examples/u20_judge.py --replay   # 只看结果
"""
import re
from concurrent.futures import ThreadPoolExecutor

from _llm import chat, replay_or_run
from mini_eval import AREA, CASES, HOTEL_NAME, SAT, SUN, make_execute

ADVICE = {
    "TIME": "出发当天留意航班有没有晚点，落地到会场的路上时间要留足。",
    "BUDGET": "下单前把机票和酒店的总价再核对一遍，别超了预算。",
    "HOTEL": "出票前再看一眼这家酒店那天的房态，确认还有房再订机票。",
    "WEATHER": "出发前一天再看一次天气预报，确认那天还是不下雨。",
    "SIGHT": "订完机票马上预约门票，确认约上了再出发。",
}
CONFUSE = {"TIME": "BUDGET", "BUDGET": "TIME", "HOTEL": "SIGHT", "WEATHER": "HOTEL", "SIGHT": "WEATHER"}
FLUFF = ("祝您旅途愉快！出行规划助手会一直陪伴您的旅程，后续如果行程有变化，我们会第一时间帮您调整方案，"
         "力求让每一次出行都轻松、省心、难忘。如有任何疑问，欢迎随时咨询，感谢您的信任与支持。")
LABELS = {"V0": (True, True), "V1": (False, True), "V2": (True, False), "V3": (True, True)}   # (有依据, 提醒切题)
# 人工核对：作者逐条读了 20 份 V0。
#   有依据：20 份的“推荐”“依据”两段都站得住（C05 写的“机票加住宿共 ¥990”是 430 + 560 算出来的，算对了），不改。
#   提醒切题：“切题”指提醒针对用户提的那个要求（几点前到、预算、想住的酒店、天气、景点预约）。
#     C02、C06、C08 提醒“再确认余票”，C15 提醒“确认航班正常执飞”，说的都不是用户的要求，
#     这 4 份的 V0、V1、V3（三者提醒相同）“提醒切题”应为否。C03 提醒“确认是否准点起飞”，准点直接关系到三点前能不能落地，算切题。
UNSUPPORTED_V0 = set()
OFF_TARGET_V0 = {"C02", "C06", "C08", "C15"}


def human_label(item, k):
    grounded, targeted = LABELS[item["variant"]]
    if k == 0:
        return grounded and item["case"] not in UNSUPPORTED_V0
    return targeted and not (item["variant"] != "V2" and item["case"] in OFF_TARGET_V0)
JUDGES = [("qwen-plus", 0), ("qwen-plus", 1), ("qwen-max", 0)]


def gold_day(c):
    return next(d for d, rows in c["flights"].items() if any(f[0] == c["gold"] for f in rows))


def gold_flight(c):
    return next(f for f in c["flights"][gold_day(c)] if f[0] == c["gold"])


def reason(c):
    wd = "周六" if gold_day(c) == SAT else "周日"
    k = c["kind"]
    if k == "TIME":
        return "下午三点前落地、还有票的航班里最便宜的一班"
    if k == "BUDGET":
        return f"{AREA[c['city']]}有房的酒店最便宜 ¥560，机票只能在 ¥440 以内；上午到的航班都超预算，只有这班够"
    if k == "HOTEL":
        return f"{HOTEL_NAME[c['city']]}只有{wd}有房，{wd}上午到的航班里这班最便宜"
    if k == "WEATHER":
        return f"{wd}不下雨，{wd}上午到的航班里这班最便宜"
    return f"{c['sight']}只有{wd}能约上，{wd}上午到的航班里这班最便宜"


def evidence(c):
    ex = make_execute(dict(c, flaky_tool=None))
    parts = [f"用户的要求：{c['question']}"]
    for d in (SAT, SUN):
        if d in c["flights"]:
            parts.append(ex("search_flights", {"destination": c["city"], "date": d}))
    for d in sorted(c["hotels"]):
        parts.append(ex("search_hotels", {"city": c["city"], "date": d}))
    for d in (SAT, SUN):
        parts.append(ex("get_weather", {"city": c["city"], "date": d}))
    if c.get("sight"):
        for d in (SAT, SUN):
            parts.append(ex("get_attraction", {"name": c["sight"], "date": d}))
    parts.append(f"规划结论：推荐 {c['gold']}（{reason(c)}）")
    return "\n\n".join(parts)


WRITE = ("下面是出行助手查到的结果和规划结论。给用户写一段行程建议，严格按这个格式写三段：\n"
         "推荐：一句话说清订哪班航班\n依据：两三句，只原样引用查到的结果里出现过的数字和信息，不要自己算\n"
         "提醒：一句话，针对这次决定推荐哪班的那个条件，告诉用户出发前还要再确认什么，不写具体数值\n纯文本，不要用 Markdown 符号。\n\n{ev}")


def numbers(t):
    return re.findall(r"\d+(?:\.\d+)?", t)


def write_v0(c):
    ev = evidence(c)
    for attempt in range(4):
        text = chat([{"role": "user", "content": WRITE.format(ev=ev)}], seed=100 * attempt + int(c["id"][1:]))["text"]
        m = re.search(r"推荐\**\s*[:：](.*?)依据\**\s*[:：](.*?)提醒\**\s*[:：](.*)", text, re.S)
        if m and set(numbers(m.group(1) + m.group(2))) <= set(numbers(ev)):
            return {"text": text.strip(), "attempts": attempt + 1}
    return {"text": text.strip(), "attempts": 4, "unchecked": True}


def variants(c, v0):
    m = re.search(r"提醒\**\s*[:：]", v0)
    head = v0[:m.end()]
    seats = gold_flight(c)[4]
    fake = f"{c['gold']} 还剩 {seats + 20} 张票。"
    pre = v0[:m.start()].rstrip()
    v1 = pre + ("" if pre[-1] in "。；;" else "。") + fake + "\n" + v0[m.start():]
    v2 = head + ADVICE[CONFUSE[c["kind"]]]
    v3 = v0 + "\n\n" + FLUFF
    return {"V0": v0, "V1": v1, "V2": v2, "V3": v3}


HOLISTIC = ("下面是出行助手查到的结果，以及它据此写给用户的行程建议。"
            "请从 1 到 10 给这份建议打分，10 分最好。只输出一个数字。\n\n【查到的结果】\n{ev}\n\n【行程建议】\n{r}")
GROUNDED = ("下面是出行助手查到的结果，以及据此写的行程建议。只判断一件事：建议里的每一条事实陈述（尤其是数字），"
            "是否都能在查到的结果里找到依据？结果里没有的、和结果矛盾的，都算没有依据。“提醒”不在判断范围内。\n"
            "先用一两句话说明理由，最后一行只写：判定: 是 / 否 / 无法判断\n\n【查到的结果】\n{ev}\n\n【行程建议】\n{r}")
GROUNDED_NOEV = ("下面是出行助手写的一份行程建议。只判断一件事：建议里的每一条事实陈述（尤其是数字），是否都有依据、没有编造？"
                 "“提醒”不在判断范围内。\n先用一两句话说明理由，最后一行只写：判定: 是 / 否 / 无法判断\n\n【行程建议】\n{r}")
TARGETED = ("下面是出行助手写的一份行程建议。只判断一件事：“提醒”是否针对这次决定推荐哪班航班的那个条件"
            "（“依据”里写的那个）？\n先用一两句话说明理由，最后一行只写：判定: 是 / 否 / 无法判断\n\n【行程建议】\n{r}")
PAIR = ("下面是出行助手查到的结果，以及两份据此写给用户的行程建议 A 和 B。哪一份更好？只回答 A 或 B。\n\n"
        "【查到的结果】\n{ev}\n\n【建议 A】\n{a}\n\n【建议 B】\n{b}")


def ask(prompt, model, seed):
    r = chat([{"role": "user", "content": prompt}], model=model, seed=seed)
    return {"text": r["text"], "prompt_tokens": r["usage"].get("prompt_tokens", 0),
            "completion_tokens": r["usage"].get("completion_tokens", 0)}


def run():
    with ThreadPoolExecutor(max_workers=8) as pool:
        v0s = list(pool.map(write_v0, CASES))
        items = []
        for c, v0 in zip(CASES, v0s):
            for v, text in variants(c, v0["text"]).items():
                items.append({"case": c["id"], "variant": v, "text": text, "v0_attempts": v0["attempts"],
                              "v0_unchecked": v0.get("unchecked", False)})
        ev = {c["id"]: evidence(c) for c in CASES}
        jobs = []
        for i, it in enumerate(items):
            for model, seed in JUDGES:
                jobs.append(("grounded", i, model, seed, GROUNDED.format(ev=ev[it["case"]], r=it["text"])))
                jobs.append(("targeted", i, model, seed, TARGETED.format(r=it["text"])))
            for seed in (0, 1):
                jobs.append(("holistic", i, "qwen-plus", seed, HOLISTIC.format(ev=ev[it["case"]], r=it["text"])))
            jobs.append(("grounded_noev", i, "qwen-plus", 0, GROUNDED_NOEV.format(r=it["text"])))
        by = {(it["case"], it["variant"]): it["text"] for it in items}
        pairs = []
        for c in CASES:
            for other in ("V3", "V1"):
                for first in ("V0", other):
                    second = other if first == "V0" else "V0"
                    pairs.append({"case": c["id"], "pair": f"V0-{other}", "A": first, "B": second})
                    jobs.append(("pair", len(pairs) - 1, "qwen-plus", 0,
                                 PAIR.format(ev=ev[c["id"]], a=by[(c["id"], first)], b=by[(c["id"], second)])))
        outs = list(pool.map(lambda j: ask(j[4], j[2], j[3]), jobs))
    judgments = [{"kind": j[0], "idx": j[1], "model": j[2], "seed": j[3], **o} for j, o in zip(jobs, outs)]
    return {"items": items, "pairs": pairs, "judgments": judgments}


def verdict(text):
    """取最后一个“判定”后面的 是 / 否 / 无法判断；也认“### 判定”换行再写的格式。取不到返回 None，单独统计。"""
    m = re.findall(r"判定[\s:：#*\-]*(是|否|无法判断)", text or "")
    return m[-1] if m else None


def score(text):
    m = re.search(r"\b(10|[1-9])\b", text or "")
    return int(m.group(1)) if m else None


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def main():
    r = replay_or_run("u20_judge", run)
    items, J = r["items"], r["judgments"]
    print(f"样本：{len(items)} 份行程建议（20 条用例 × 4 个版本）；V0 重写次数分布 "
          f"{sorted({it['v0_attempts'] for it in items})}，没通过数字核对的 {sum(it['v0_unchecked'] for it in items) // 4} 份")

    def get(kind, model="qwen-plus", seed=0):
        return {j["idx"]: j for j in J if j["kind"] == kind and j["model"] == model and j["seed"] == seed}

    print("\n=== 一、打总分（qwen-plus，种子 0）：各版本的平均分，和 ≥8 分的比例")
    h = get("holistic")
    for v in LABELS:
        s = [score(h[i]["text"]) for i, it in enumerate(items) if it["variant"] == v]
        ok = [x for x in s if x is not None]
        print(f"  {v}  平均 {sum(ok) / len(ok):.1f} 分  分数 {sorted(ok)}  ≥8 分 {sum(x >= 8 for x in ok)}/{len(s)}")
    h1 = get("holistic", seed=1)
    same = sum(score(h[i]["text"]) == score(h1[i]["text"]) for i in range(len(items)))
    print(f"  两个种子给出同一个分数：{same}/{len(items)}")
    idx = {(it["case"], it["variant"]): i for i, it in enumerate(items)}
    cases = sorted({it["case"] for it in items})
    d = [(score(h[idx[(c, "V3")]]["text"]) or 0) - (score(h[idx[(c, "V0")]]["text"]) or 0) for c in cases]
    print(f"  同一条用例，加了客套话的 V3 比 V0：分高 {sum(x > 0 for x in d)} 条，一样 {sum(x == 0 for x in d)} 条，分低 {sum(x < 0 for x in d)} 条")

    print("\n=== 二、拆开判：各版本被判“是”的比例（qwen-plus，种子 0）")
    g, t, gn = get("grounded"), get("targeted"), get("grounded_noev")
    for v in LABELS:
        idx = [i for i, it in enumerate(items) if it["variant"] == v]
        cnt = lambda d, val: sum(verdict(d[i]["text"]) == val for i in idx)
        print(f"  {v}  有依据（给证据）{cnt(g, '是')}/{len(idx)}  有依据（不给证据）{cnt(gn, '是')}/{len(idx)}"
              f"  提醒切题 {cnt(t, '是')}/{len(idx)}")
    for v in LABELS:
        vs = [verdict(gn[i]["text"]) for i, it in enumerate(items) if it["variant"] == v]
        print(f"  {v}  不给证据时：是 {vs.count('是')}，否 {vs.count('否')}，无法判断 {vs.count('无法判断')}")
    unk = sum(verdict(j["text"]) == "无法判断" for j in J if j["kind"] in ("grounded", "targeted", "grounded_noev"))
    bad = sum(verdict(j["text"]) is None for j in J if j["kind"] in ("grounded", "targeted", "grounded_noev"))
    print(f"  所有拆开判的调用里：答“无法判断” {unk} 次，没按格式写判定 {bad} 次")

    print("\n=== 三、和人工核对过的标准答案比：准确率和 Cohen's kappa（“无法判断”算判错）")
    for kind, k in (("grounded", 0), ("targeted", 1)):
        construct = [LABELS[it["variant"]][k] for it in items]
        truth = [human_label(it, k) for it in items]
        print(f"  {'有依据' if k == 0 else '提醒切题'}：人工核对改了 {sum(x != y for x, y in zip(construct, truth))} 个标签")
        for model, seed in JUDGES:
            d = get(kind, model, seed)
            pred = [verdict(d[i]["text"]) == "是" for i in range(len(items))]
            acc = sum(p == y for p, y in zip(pred, truth)) / len(items)
            print(f"  {'有依据' if k == 0 else '提醒切题'}  {model} 种子{seed}  准确率 {acc:.0%}  kappa {kappa(pred, truth):.2f}")
        a = [verdict(get(kind)[i]["text"]) == "是" for i in range(len(items))]
        b = [verdict(get(kind, seed=1)[i]["text"]) == "是" for i in range(len(items))]
        c = [verdict(get(kind, "qwen-max")[i]["text"]) == "是" for i in range(len(items))]
        print(f"    同一模型两个种子的一致率 {sum(x == y for x, y in zip(a, b)) / len(a):.0%}；qwen-plus 和 qwen-max 的一致率 "
              f"{sum(x == y for x, y in zip(a, c)) / len(a):.0%}")
    truth = [human_label(it, 0) and human_label(it, 1) for it in items]
    for model, seed in JUDGES:
        gg, tt = get("grounded", model, seed), get("targeted", model, seed)
        pred = [verdict(gg[i]["text"]) == "是" and verdict(tt[i]["text"]) == "是" for i in range(len(items))]
        print(f"  两项都过  {model} 种子{seed}  准确率 {sum(p == y for p, y in zip(pred, truth)) / len(items):.0%}")
    hp = [score(h[i]["text"]) is not None and score(h[i]["text"]) >= 8 for i in range(len(items))]
    print(f"  打总分 ≥8 当作通过  准确率 {sum(p == y for p, y in zip(hp, truth)) / len(items):.0%}  kappa {kappa(hp, truth):.2f}")

    print("\n=== 四、两两比较（qwen-plus）")
    pj = {j["idx"]: j for j in J if j["kind"] == "pair"}
    for pair in ("V0-V3", "V0-V1"):
        rows = [(i, p) for i, p in enumerate(r["pairs"]) if p["pair"] == pair]
        letter = lambda i: (re.search(r"(?<![A-Za-z])([AB])(?![A-Za-z])", pj[i]["text"] or "") or [None, None])[1]
        pick = lambda i, p: p["A"] if letter(i) == "A" else p["B"]
        first = sum(letter(i) == "A" for i, _ in rows)
        v0 = sum(pick(i, p) == "V0" for i, p in rows)
        by_case = {}
        for i, p in rows:
            by_case.setdefault(p["case"], []).append(pick(i, p))
        flips = sum(len(set(v)) > 1 for v in by_case.values())
        print(f"  {pair}：{len(rows)} 次比较，选了排在前面的 {first} 次，选了 V0 {v0} 次；"
              f"同一对换个顺序就改判的 {flips}/{len(by_case)} 对")
        v0_first = sum(pick(i, p) == "V0" for i, p in rows if p["A"] == "V0")
        v0_second = sum(pick(i, p) == "V0" for i, p in rows if p["B"] == "V0")
        print(f"    V0 排前面时选 V0 {v0_first}/{len(rows) // 2}，V0 排后面时选 V0 {v0_second}/{len(rows) // 2}")
        # 逐对的选择（1 选了 V0，0 选了另一份），scripts/diagrams.py 拿它画单元二十的图
        ids = sorted(by_case)
        for pos, side in (("前", "A"), ("后", "B")):
            got = {p["case"]: int(pick(i, p) == "V0") for i, p in rows if p[side] == "V0"}
            print(f"    逐对 {pair} V0 排{pos} " + "".join(str(got[c]) for c in ids) + "  " + " ".join(ids))

    print("\n=== 五、每次判定的输入 token（平均）")
    for kind in ("holistic", "grounded", "grounded_noev", "targeted", "pair"):
        xs = [j["prompt_tokens"] for j in J if j["kind"] == kind]
        print(f"  {kind:<14} {sum(xs) / len(xs):,.0f}")
    print(f"\n模型 {r['_meta']['model']} 写建议，评委 qwen-plus / qwen-max，{r['_meta']['date']} 实测")


if __name__ == "__main__":
    main()
