"""执行一个任务：从事件日志恢复，每一步先写事件再往下走。示例只模拟只读工具的结果写完后中断。

恢复时，最后一条模型回复里还没有结果的工具调用要补执行。这里的工具都是只读查询，补执行是安全的；
有副作用的工具，要按每次确认的业务操作做幂等，并核对外部状态（单元十六）。

配置里可以打开两条 harness 规则（单元二十七），不打开时行为不变：
    harness.tool_retry      工具返回超时（504），程序自动再调一次，不靠模型想起来重试
    harness.key_evidence    用户的话里出现某个关键词（比如“不下雨”），对应的工具（get_weather）
                            一次都没成功返回过，就拦下推荐，返回缺证据的说明。演示不接人工队列
"""
import json

from mini_agent import assistant_message
from mini_trip import verdict


class Crash(Exception):
    """模拟 worker 进程在这一刻死掉：任务状态不更新，租约到期后由别的 worker 接手。"""


def checked_reply(payload):
    if payload.get("finish_reason") == "length":
        raise ValueError("模型回复被截断，本轮工具请求全部作废")
    return payload["message"]


def rebuild(cfg, question, events):
    messages = [{"role": "system", "content": cfg["system_prompt"]}, {"role": "user", "content": question}]
    turns = tokens = 0
    pending = {}
    for e in events:
        p = e["payload"]
        if e["type"] == "model":
            message = checked_reply(p)
            messages.append(message)
            # 只核对本轮请求。上一轮的同名 ID 不能冲掉本轮待办。
            pending = {c["id"]: c for c in message.get("tool_calls", [])}
            turns += 1
            tokens += p["usage"].get("prompt_tokens", 0) + p["usage"].get("completion_tokens", 0)
        elif e["type"] == "tool":
            messages.append({"role": "tool", "tool_call_id": p["id"], "content": p["result"]})
            pending.pop(p["id"], None)
    return messages, list(pending.values()), turns, tokens


def is_timeout(result):
    return result.startswith('{"error"') and "504" in result


def check_evidence(cfg, question, pred, events):
    rule = (cfg.get("harness") or {}).get("key_evidence")       # {关键词: [必须成功调用过的工具]}
    if not rule or pred in (None, "UNKNOWN"):
        return pred, None
    need = sorted({t for word, tools in rule.items() if word in question for t in tools})
    ok = {e["payload"]["name"] for e in events if e["type"] == "tool" and e["payload"]["ok"]}
    if not need or set(need) <= ok:
        return pred, None
    return "UNKNOWN", "关键查询没有成功，暂时无法推荐航班。可以稍后再查，或请人工核对。"


def run_job(job, cfg, cid, gateway, store, execute, lease_s, fault=None):
    jid = job["job_id"]
    retry = (cfg.get("harness") or {}).get("tool_retry")
    old = store.events(jid)
    if old and old[-1]["type"] == "final":    # 已记结果，来不及更新任务表
        return old[-1]["payload"]
    if old:
        store.append(job, "resume", {"attempt": job["attempts"], "worker": job["worker"], "after_seq": old[-1]["seq"]})
    else:
        store.append(job, "start", {"config_id": cid, "worker": job["worker"]})
    messages, pending, turns, tokens = rebuild(cfg, job["question"], old)
    limits = cfg["limits"]
    while True:
        # 正常运行和中断恢复走同一条交付路径。完整回复已经入账时，不再问一次模型。
        last = messages[-1]
        if last["role"] == "assistant" and not last.get("tool_calls"):
            raw = verdict(last["content"])
            pred, blocked = check_evidence(cfg, job["question"], raw, store.events(jid))
            result = {"answer": blocked or last["content"], "pred": pred, "model_pred": raw,
                      "stop": "done", "turns": turns, "tokens": tokens}
            store.append(job, "final", result)
            return result
        store.renew(job, lease_s)
        for call in pending:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = None
            result = execute(name, args) if isinstance(args, dict) else '{"error": "参数不是合法的 JSON"}'
            retried = False
            if retry and is_timeout(result):
                result, retried = execute(name, args), True
            store.append(job, "tool", {"id": call["id"], "name": name, "args": args, "result": result,
                                       "ok": not result.startswith('{"error"'), "retried": retried})
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            if fault:
                fault(job, store.events(jid))
        if turns >= limits["max_turns"] or tokens >= limits["max_tokens_per_job"]:
            result = {"answer": None, "pred": None, "stop": "budget", "turns": turns, "tokens": tokens}
            store.append(job, "final", result)
            return result
        r = gateway.call(messages=messages, model=cfg["model"], tools=cfg["tools"], **cfg["params"])
        # 截断的参数可能连字段都不齐。只记停止原因和用量，接手时也要阻止执行。
        payload = {"finish_reason": r.get("finish_reason"), "usage": r.get("usage", {}), "latency": r.get("latency")}
        if payload["finish_reason"] != "length":
            payload["message"] = assistant_message(r)
        store.append(job, "model", payload)
        msg = checked_reply(payload)
        messages.append(msg)
        turns += 1
        tokens += payload["usage"].get("prompt_tokens", 0) + payload["usage"].get("completion_tokens", 0)
        pending = msg.get("tool_calls") or []
