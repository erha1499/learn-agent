"""单元七 · 工具的报错信息也是提示词：报错写得好不好，模型能不能自己改对？

用户说“公司协议酒店”，没给酒店编号；get_hotel 要的是 H-CD-02 这样的编号（参数说明里不给例子）。
模型猜错编号时，工具返回两种报错之一，各跑 5 遍：
  A. 只有错误码：{"error": "404 Not Found"}
  B. 说清原因和下一步：找不到这家酒店，编号长什么样，成都现有哪些酒店、哪家是公司协议酒店
记下：最后有没有查到 H-CD-02、调了几次工具、有没有反问用户。

    python examples/u07_errors.py            # 真调模型（约 30 次）
    python examples/u07_errors.py --replay
"""
import json

from _llm import replay_or_run
from mini_agent import run_agent
from mini_trip import HOTELS, SYSTEM, date_of

Q = "这周六去成都出差，公司协议酒店那晚还有房吗？"
GET_HOTEL = {"type": "function", "function": {
    "name": "get_hotel",
    "description": "查询一家酒店某天入住的房态和价格",
    "parameters": {"type": "object", "properties": {
        "hotel_id": {"type": "string", "description": "酒店编号"},
        "date": {"type": "string", "description": "入住日期，YYYY-MM-DD"}},
        "required": ["hotel_id", "date"]}}}
CD = {h[0]: h for h in HOTELS[("成都", "2026-12-19")]}
KNOWN = "、".join(f"{i}（{h[1]}{'，公司协议酒店' if i == 'H-CD-02' else ''}）" for i, h in CD.items())


def make_execute(helpful):
    def ex(name, args):
        h = CD.get((args.get("hotel_id") or "").strip())
        if h and date_of(args.get("date")) == "2026-12-19":
            return f"{h[0]}  {h[1]}（{h[2]}）  2026-12-19 入住  ¥{h[3]}/晚  " + (f"剩 {h[5]} 间" if h[5] else "满房")
        if helpful:
            return json.dumps({"error": f"找不到酒店 {args.get('hotel_id')!r}。酒店编号形如 H-CD-01。成都现有酒店：{KNOWN}"},
                              ensure_ascii=False)
        return json.dumps({"error": "404 Not Found"})
    return ex


def run():
    out = {}
    for mode in ("bare", "helpful"):
        out[mode] = []
        for seed in range(5):
            a = run_agent(Q, SYSTEM, [GET_HOTEL], make_execute(mode == "helpful"), max_turns=8, seed=seed)
            ids = [c["args"].get("hotel_id") for t in a["trace"] for c in t["calls"]]
            out[mode].append({"ids": ids, "found": "H-CD-02" in ids, "tool_calls": len(ids),
                              "answer": (a["answer"] or "")[-160:]})
    return out


r = replay_or_run("u07_errors", run)
for mode, label in (("bare", "A. 只有错误码"), ("helpful", "B. 说清原因和下一步")):
    runs = r[mode]
    print(f"{label}：查到 H-CD-02 {sum(x['found'] for x in runs)}/5，平均调工具 {sum(x['tool_calls'] for x in runs) / 5:.1f} 次")
    for x in runs:
        print(f"    依次尝试的编号 {x['ids']}  结尾：{x['answer'][-70:]!r}")
print(f"\n模型 {r['_meta']['model']}，{r['_meta']['date']} 实测")
