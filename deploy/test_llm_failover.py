# -*- coding: utf-8 -*-
"""验证 LLM 兜底链路：厂商下线模型后能否自动切到下一个模型。

场景：minimax 的 MiniMax-Text-01 已被官方下线（HTTP 200 + status_code=2069），
配置里若仍写旧模型名，兜底就会静默失效。这里强制走 minimax 分支验证自动切换。
"""
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "crawled"))

ENV_FILE = Path(r"C:\kaifa_teacher\leqixiang-website\gaokao-app.env")
for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

import llm

llm.PROVIDERS = [llm.PROVIDERS[1]]          # 只留 minimax
llm.PROVIDERS[0]["model"] = "MiniMax-Text-01"   # 已被官方下线的模型
llm.PROVIDERS[0]["key"] = os.environ["MINIMAX_API_KEY"]

c = llm.LLMClient.instance()
r = c.complete([{"role": "user", "content": "say OK"}], max_tokens=20, timeout=45)

content = (r.get("choices") or [{}])[0].get("message", {}).get("content", "")
print("provider =", r.get("_provider"))
print("model    =", r.get("_model"))
print("err      =", r.get("_err"))
print("content  =", repr(content[:120]))
print("dead     =", c._dead_models)
print("health   =", json.dumps(c.health(), ensure_ascii=False))

ok = r.get("_provider") == "minimax" and not r.get("_err") and "MiniMax-Text-01" not in (r.get("_model") or "")
print("\n结果:", "通过 —— 已自动切换到可用模型" if ok else "失败")
sys.exit(0 if ok else 1)
