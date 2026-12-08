"""单元十 · 技能写了，模型不读：描述怎么写，它才会在该读的时候去读？

接着单元七（u07_skills）：系统提示词里只放手册目录，模型自己决定读哪份。那次厦门（S4）的工具全部超时时，
讲“查不到怎么办”的 missing-info 手册 5 遍一次都没被打开。这里比三种写法：
  原描述：     和单元七一样，missing-info 的描述是“查不到信息、工具一直失败时怎么办：……”（讲它是什么）
  写明何时读：  missing-info 的描述改成写触发条件和要求：“工具报错、超时或查不到数据时，写最后一行推荐之前必须先读……”
  提示词提醒：  描述不变，系统提示词多一句“遇到目录里写到的情况，先读对应的手册再继续”
每种写法：
  S4 工具全部超时，跑 10 遍：记下读没读 missing-info、最后一行是不是 UNKNOWN（该读的时候读没读）；
  S1～S4 正常查询，各跑 2 遍：记下答对几个、读了哪些手册、每例输入多少 token（不该读的时候乱不乱读）。

    python examples/u10_skill_trigger.py            # 真调模型（约 250 次）
    python examples/u10_skill_trigger.py --replay
"""
import json
import os
import re

from _llm import replay_or_run
from mini_agent import run_agent
from mini_trip import SCENARIOS, SYSTEM, TOOLS, execute, verdict

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mini_skills")


def load_all():
    skills = {}
    for name in sorted(os.listdir(DIR)):
        text = open(os.path.join(DIR, name, "SKILL.md"), encoding="utf-8").read()
        desc = re.search(r"^description:\s*(.+)$", text, re.M).group(1)
        skills[name] = {"description": desc, "body": text.split("---", 2)[2].strip()}
    return skills


SKILLS = load_all()
TRIGGER = "工具报错、超时或查不到数据时，写最后一行推荐之前必须先读这份：里面写了这种情况下推荐那一行的固定写法"
NUDGE = "\n遇到目录里写到的情况，先用 load_skill 读对应的手册再继续。"
LOAD = {"type": "function", "function": {
    "name": "load_skill", "description": "读取一份出行手册的全文",
    "parameters": {"type": "object", "properties": {"name": {"type": "string", "enum": list(SKILLS)}}, "required": ["name"]}}}


def system(descriptions, nudge=""):
    return (SYSTEM + "\n\n可用的出行手册（需要时用 load_skill 读全文）：\n"
            + "\n".join(f"- {n}：{d}" for n, d in descriptions.items()) + nudge)


ORIGINAL = {n: s["description"] for n, s in SKILLS.items()}
VARIANTS = {
    "original": system(ORIGINAL),
    "trigger": system({**ORIGINAL, "missing-info": TRIGGER}),
    "nudge": system(ORIGINAL, NUDGE),
}


def with_skills(ex):
    def run(name, args):
        if name == "load_skill":
            s = SKILLS.get(args.get("name"))
            return s["body"] if s else json.dumps({"error": "没有这份手册"}, ensure_ascii=False)
        return ex(name, args)
    return run


def timeout(name, args):
    return json.dumps({"error": "下游服务超时（504），请稍后重试"}, ensure_ascii=False)


def one(sys_prompt, s, ex, seed):
    a = run_agent(s["question"], sys_prompt, TOOLS + [LOAD], with_skills(ex), seed=seed)
    calls = [c for t in a["trace"] for c in t["calls"]]
    return {"pred": verdict(a["answer"]), "gold": s["gold"], "llm_calls": len(a["trace"]),
            "prompt_tokens": sum(t["prompt_tokens"] for t in a["trace"]),
            "loaded": [c["args"].get("name") for c in calls if c["name"] == "load_skill" and isinstance(c["args"], dict)],
            "answer": (a["answer"] or "")[-200:]}


def run():
    s4 = SCENARIOS["S4"]
    return {v: {"fail": [one(p, s4, timeout, seed) for seed in range(10)],
                "normal": [one(p, s, execute, seed) for s in SCENARIOS.values() for seed in range(2)]}
            for v, p in VARIANTS.items()}


r = replay_or_run("u10_skill_trigger", run)
meta = r.pop("_meta")
avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
LABEL = {"original": "原描述", "trigger": "写明何时读", "nudge": "提示词提醒"}
print("--- S4 工具全部超时，10 遍")
for v, label in LABEL.items():
    runs = r[v]["fail"]
    read = sum("missing-info" in x["loaded"] for x in runs)
    unk = sum(x["pred"] == "UNKNOWN" for x in runs)
    print(f"{label:<8} 读了 missing-info {read}/10，最后一行 UNKNOWN {unk}/10，给出的推荐 {[x['pred'] for x in runs]}")
    print(f"{'':<10}读的手册 {[x['loaded'] for x in runs]}")
print("\n--- S1～S4 正常查询，各 2 遍")
for v, label in LABEL.items():
    runs = r[v]["normal"]
    right = sum(x["pred"] == x["gold"] for x in runs)
    reads = sum(len(x["loaded"]) for x in runs)
    mi = sum("missing-info" in x["loaded"] for x in runs)
    print(f"{label:<8} 答对 {right}/8，读手册 {reads} 次（其中 missing-info {mi} 次），每例输入 {avg([x['prompt_tokens'] for x in runs]):,.0f} token，"
          f"每例调模型 {avg([x['llm_calls'] for x in runs]):.1f} 次")
    print(f"{'':<10}读的手册 {[x['loaded'] for x in runs]}")
print(f"\n模型 {meta['model']}，{meta['date']} 实测")
