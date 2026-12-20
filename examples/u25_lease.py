"""单元二十五 · 同一个任务被重新领取，旧执行者才返回。只用临时数据库，不调模型。"""
import json
import os
import tempfile

from skeleton.config import behavior_config, config_id
from skeleton.runner import run_job
from skeleton.store import Store, Superseded


def late_result(store, protected):
    jid = store.submit("去青岛，帮我选一班", "旅客", "演示配置")
    first = store.claim("甲", -1)   # 让第一次领取立即过期，免去实际等待
    second = store.claim("乙", 60)
    assert first["job_id"] == second["job_id"] == jid
    assert (first["attempts"], second["attempts"]) == (1, 2)
    if protected:
        # 乙还在做，甲不能续租、记事件、报错或提前完成。
        for write in (lambda: store.renew(first, 60), lambda: store.append(first, "tool", {}),
                      lambda: store.fail(first, "超时"), lambda: store.finish(first, "甲")):
            try:
                write()
            except Superseded:
                continue
            raise AssertionError("旧执行者仍能写入")
    store.finish(second, "乙")
    if protected:
        try:
            store.finish(first, "甲")
        except Superseded:
            pass
    else:
        # 旧版的条件只有任务 ID。即使乙已经提交，甲仍会把结果改回去。
        with store.db() as db:
            db.execute("UPDATE jobs SET status = 'done', result = ? WHERE job_id = ?", (json.dumps("甲"), jid))
    return json.loads(next(j["result"] for j in store.jobs() if j["job_id"] == jid))


def recover_answer(store):
    """分别在模型回复和最终结果落盘后中断。没有接入模型网关和工具，重复调用就会报错。"""
    cfg = behavior_config()
    cid = config_id(cfg)
    jid = store.submit("去青岛，帮我选一班", "旅客", cid)
    first = store.claim("甲", -1)
    store.append(first, "model", {"message": {"role": "assistant", "content": "推荐: SC5053"}, "usage": {}})
    # 乙补上交付前的检查，保存最终结果，来不及更新任务表。
    result = run_job(store.claim("乙", -1), cfg, cid, None, store, None, -1)
    third = store.claim("丙", 60)
    recovered = run_job(third, cfg, cid, None, store, None, 60)
    store.finish(third, recovered)
    assert result == recovered and result["pred"] == "SC5053"
    assert [e["type"] for e in store.events(jid)] == ["model", "resume", "final"]
    return recovered["pred"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(os.path.join(tmp, "trip.db"))
        before, after = late_result(store, False), late_result(store, True)
        assert (before, after) == ("甲", "乙")
        print(f"乙接手并提交，甲迟到。只核对任务 ID 留下{before}的结果，核对领取次数和状态留下{after}的结果。")
        print(f"完整回复已保存，两次接手都不用再问模型，最终交付 {recover_answer(store)}。")
