"""单元一 · 要同一个问题 30 次都得到一模一样的输出，该怎么设？

同一个问题（和 u01_determinism 一样），五种设置每轮调 30 次，数有几种不同的输出、第一次分叉在第几个字。
temperature=0 的三种设置各跑 3 轮：偶尔出现的分叉不可控，只跑一轮看不出来。
  A. temperature=0，不传 seed，一次发一个
  B. temperature=0，seed=42，一次发一个
  C. temperature=0，seed=42，30 个请求同时发（服务端更可能把它们和别的请求凑成不同大小的批）
  D. temperature=0.7，不传 seed，一次发一个
  E. temperature=0.7，seed=42，一次发一个
再看第六种做法 F：不靠采样参数，在自己这边按“请求内容的哈希”缓存第一次的回答，之后直接返回。

    python examples/u01_reproducible.py            # 真调模型（约 330 次，每次不到 120 个 token，十几分钟）
    python examples/u01_reproducible.py --replay
"""
import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from _llm import MODEL, chat, replay_or_run

PROMPT = "用两句话说明周末从上海去成都玩要注意什么，并给出第一步该做什么。"
N = 30
CONFIGS = {
    "A": {"label": "temperature=0，不传 seed，一次发一个", "params": {"temperature": 0}, "parallel": False, "rounds": 3},
    "B": {"label": "temperature=0，seed=42，一次发一个", "params": {"temperature": 0, "seed": 42}, "parallel": False, "rounds": 3},
    "C": {"label": "temperature=0，seed=42，30 个同时发", "params": {"temperature": 0, "seed": 42}, "parallel": True, "rounds": 3},
    "D": {"label": "temperature=0.7，不传 seed，一次发一个", "params": {"temperature": 0.7}, "parallel": False, "rounds": 1},
    "E": {"label": "temperature=0.7，seed=42，一次发一个", "params": {"temperature": 0.7, "seed": 42}, "parallel": False, "rounds": 1},
}


def ask(params):
    return chat([{"role": "user", "content": PROMPT}], max_tokens=120, **params)["text"].strip()


def run():
    out = {"prompt": PROMPT, "answers": {}}
    for k, c in CONFIGS.items():
        out["answers"][k] = []
        for _ in range(c["rounds"]):
            if c["parallel"]:
                with ThreadPoolExecutor(max_workers=N) as pool:
                    out["answers"][k].append(list(pool.map(lambda _: ask(c["params"]), range(N))))
            else:
                out["answers"][k].append([ask(c["params"]) for _ in range(N)])
    # F：应用层缓存。键是“模型 + 消息 + 参数”的哈希，第一次真调，之后直接返回存下的回答
    cache, calls, answers = {}, 0, []
    request = {"model": MODEL, "messages": [{"role": "user", "content": PROMPT}], "temperature": 0, "max_tokens": 120}
    key = hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    for _ in range(N):
        if key not in cache:
            cache[key] = ask({"temperature": 0})
            calls += 1
        answers.append(cache[key])
    out["answers"]["F"] = [answers]
    out["cache"] = {"key": key, "model_calls": calls}
    return out


def first_split(texts):
    """和最常见的那种输出比，最早在第几个字开始不一样（都一样时返回 None）。"""
    top = Counter(texts).most_common(1)[0][0]
    pos = [next((i for i, (a, b) in enumerate(zip(t, top)) if a != b), min(len(t), len(top))) for t in texts if t != top]
    return min(pos) + 1 if pos else None


r = replay_or_run("u01_reproducible", run)
print(f"问题：{r['prompt']}（每种设置 {N} 次，max_tokens=120）\n")
labels = {k: c["label"] for k, c in CONFIGS.items()}
labels["F"] = f"应用层缓存（键 {r['cache']['key']}），实际调模型 {r['cache']['model_calls']} 次"
for k, rounds in r["answers"].items():
    print(f"{k}. {labels[k]}")
    for i, texts in enumerate(rounds, 1):
        c = Counter(texts)
        split = first_split(texts)
        where = f"，最早在第 {split} 个字分叉" if split else ""
        counts = "、".join(f"×{n}" for _, n in c.most_common())
        print(f"   第 {i} 轮：{len(c)} 种输出（{counts}）{where}")
allz = [t for k in "ABC" for rnd in r["answers"][k] for t in rnd]
print(f"\ntemperature=0 的 {len(allz)} 次里一共 {len(Counter(allz))} 种输出；最常见的那种占 {Counter(allz).most_common(1)[0][1]} 次")
print("\n各设置里最常见的那种输出（前 60 个字）：")
for k, rounds in r["answers"].items():
    texts = [t for rnd in rounds for t in rnd]
    print(f"  {k}：{Counter(texts).most_common(1)[0][0].replace(chr(10), ' ')[:60]}…")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
