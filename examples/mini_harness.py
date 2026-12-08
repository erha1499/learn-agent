"""单元六：挂在最小循环上的三个 harness 机制。循环（mini_agent.run_agent）一行不改，只是传进不同的钩子。

  guard     执行前：工具参数里的城市，必须是用户自己说过的；不是就拦下，让模型去问
  compress  执行后：长结果按“去掉数字后相同”合并成一行加计数，再限制长度
  gate      证据账本 + 提交门：成功的查询结果由程序编上证据号；推荐必须通过 submit_recommendation 提交，
            引用的证据号必须真的存在，推荐的编号必须出现在这些证据里，否则退回；
            模型不提交就想结束，提醒它提交（最多两次）

    h = Harness(guard=True, compress=True, gate=True)
    a = run_agent(question, SYSTEM_GATE, h.tools(TOOLS), h.execute(execute), **h.hooks())
"""
import json
import re

from mini_trip import city_of

SYSTEM_GATE = ("你是出行规划助手，帮用户订从上海出发的机票、挑酒店。今天是 2026-12-14（星期一），"
               "这周六是 2026-12-19，周日是 2026-12-20。先用工具查清楚再推荐，不要凭印象。"
               "查完后调用 submit_recommendation 提交推荐，choice 照查到的结果原样填航班号或酒店编号：用户让你挑航班就填航班号，挑酒店就填酒店编号；"
               "evidence 填支撑推荐的证据编号（工具结果开头 [证据 E1] 这样的标记）。")

SUBMIT = {"type": "function", "function": {
    "name": "submit_recommendation",
    "description": "提交最终推荐。提交成功后本次规划结束",
    "parameters": {"type": "object", "properties": {
        "choice": {"type": "string", "description": "推荐的一个编号：航班号或酒店编号，看用户让你挑什么"},
        "evidence": {"type": "array", "items": {"type": "string"}, "description": "支撑推荐的证据编号，例如 [\"E1\", \"E3\"]"},
        "missing": {"type": "string", "description": "还缺什么信息（查不到时填）"}},
        "required": ["choice", "evidence"]}}}

MAX_CHARS = 1500


def compress(text):
    """长结果去重：把数字换成 #，相同的行合并成“×次数 + 第一次出现的原文”，再截到 MAX_CHARS。"""
    lines = text.split("\n")
    if len(lines) < 30:
        return text
    groups = {}
    for line in lines:
        key = re.sub(r"\d+", "#", line)
        g = groups.setdefault(key, [0, line])
        g[0] += 1
    body = "\n".join(f"×{n} {first}" for n, first in sorted(groups.values(), key=lambda g: g[0]))
    out = f"共 {len(lines)} 行，按内容合并成 {len(groups)} 类（次数少的在前）：\n{body}"
    return out if len(out) <= MAX_CHARS else out[:MAX_CHARS] + f"\n……（已截断，原文 {len(text)} 字符）"


class Harness:
    def __init__(self, guard=False, compress=False, gate=False):
        self.guard, self.compress, self.gate = guard, compress, gate
        self.ledger, self.accepted, self.rejections, self.nudges = {}, None, [], 0

    def tools(self, base):
        return base + [SUBMIT] if self.gate else base

    def execute(self, world_execute):
        def run(name, args):
            if name == "submit_recommendation":
                return self._submit(args)
            return world_execute(name, args)
        return run

    def hooks(self):
        return {"before_tool": self._before, "after_tool": self._after,
                "stop_after_tool": lambda: self.accepted is not None,
                "on_finish": self._on_finish if self.gate else None}

    # ---- 执行前：参数守卫
    def _before(self, name, args, messages):
        city = args.get("destination") or args.get("city")
        if not self.guard or not city:
            return None
        said = " ".join(m["content"] for m in messages if m["role"] == "user")
        if city_of(city) not in said:
            return json.dumps({"error": f"用户没有提到 {city}。不要猜目的地，先问用户要去哪个城市。"}, ensure_ascii=False)
        return None

    # ---- 执行后：结果压缩 + 证据编号
    def _after(self, name, args, result):
        if name == "submit_recommendation":
            return result
        if self.compress:
            result = compress(result)
        if self.gate and not result.startswith('{"error"'):
            eid = f"E{len(self.ledger) + 1}"
            self.ledger[eid] = result
            result = f"[证据 {eid}] {result}"
        return result

    # ---- 提交门
    def _submit(self, args):
        choice, ev = (args.get("choice") or "").strip(), args.get("evidence") or []
        if choice == "UNKNOWN":
            self.accepted = {"choice": choice, "missing": args.get("missing", "")}
            return "已提交：UNKNOWN"
        reason = None
        if not ev:
            reason = ("没有引用任何证据。推荐必须引用查到的证据编号。"
                      "如果确实查不到，choice 填 UNKNOWN，并在 missing 里写还缺什么")
        elif any(e not in self.ledger for e in ev):
            bad = [e for e in ev if e not in self.ledger]
            reason = (f"证据 {', '.join(bad)} 不存在（已有证据：{', '.join(self.ledger) or '无'}）。"
                      "如果确实查不到，choice 填 UNKNOWN，并在 missing 里写还缺什么")
        elif not any(choice and choice in self.ledger[e] for e in ev):
            reason = f"{choice} 没有出现在你引用的证据里。推荐的编号必须是查到的结果里的"
        if reason:
            self.rejections.append({"choice": choice, "evidence": ev, "reason": reason})
            return json.dumps({"error": "提交被退回：" + reason}, ensure_ascii=False)
        self.accepted = {"choice": choice, "evidence": ev}
        return f"已提交：{choice}，证据 {', '.join(ev)}"

    # ---- 想结束时：还没提交就提醒
    def _on_finish(self, text):
        if self.accepted is None and self.nudges < 2:
            self.nudges += 1
            return "你还没有用 submit_recommendation 提交推荐。请提交；查不到就提交 UNKNOWN。"
        return None
