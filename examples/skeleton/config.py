"""行为配置算一个指纹（config_id），按任务 ID 关联事件。
运维参数单独放，不进这个指纹。它们仍可能影响超时和完成率，改动后另做验证。
"""

import hashlib
import json

from mini_eval import SYSTEM, TOOLS


def behavior_config():
    return {
        "agent": "trip-planner",
        "model": "qwen-plus",
        "params": {},                                   # temperature 等；空表示用服务端默认值
        "system_prompt": SYSTEM,                        # 提示词原文，不是“v3”这样的标签
        "tools": TOOLS,                                 # 工具定义原文：描述改一个字，行为就可能变
        "limits": {"max_turns": 10, "max_tokens_per_job": 30000},
        "grader": "verdict-strict-v1",
    }


def ops_config():
    return {"workers": 4, "gateway_concurrency": 4, "max_retries": 4, "lease_s": 8}


def config_id(cfg):
    body = json.dumps(cfg, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()[:12]
