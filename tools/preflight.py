"""启动前自检：浏览器 / LLM / 数据库 / 知识库。

退出码：
  0 = 全部就绪
  2 = 浏览器未就绪（需要先启动 Chrome）
  3 = 其他致命问题
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

OK, WARN, FAIL = "  [OK]  ", "  [WARN]", "  [FAIL]"


def check_browser() -> bool:
    try:
        from csagent.cdp.client import list_targets
        pages = [t for t in list_targets(timeout=2) if t.get("type") == "page"]
    except Exception:
        print(f"{FAIL} 浏览器调试端口 9222 未就绪")
        print("         请先运行 probe\\launch_existing.bat")
        return False
    target = next((p for p in pages if "chat-merchant" in p.get("url", "")), None)
    if not target:
        print(f"{FAIL} 未找到客服工作台页面")
        print("         请在 Chrome 里打开：商家后台 -> 右下角「客服」->「使用网页版客服平台」")
        return False
    print(f"{OK} 客服工作台已连接：{target.get('url','')[:60]}")
    return True


def check_llm() -> None:
    from csagent.llm import LLMClient
    c = LLMClient()
    if not c.available:
        print(f"{WARN} 未配置 LLM_API_KEY，将使用抽取式生成（可用，话术偏生硬）")
        return
    r = c.chat([{"role": "user", "content": "hi"}], max_tokens=5)
    if r.ok:
        print(f"{OK} LLM 可用：{c.model}")
    else:
        print(f"{WARN} LLM 调用失败（{str(r.error)[:40]}），将降级为抽取式")


def check_data() -> bool:
    from csagent.kb import load_docs
    docs = load_docs_all()
    if not docs:
        print(f"{FAIL} 知识库为空：data/kb/")
        return False
    print(f"{OK} 知识库 {len(docs)} 篇")
    d = os.path.dirname("data/agent.db")
    if d:
        os.makedirs(d, exist_ok=True)
    return True


def main() -> int:
    print("=" * 56)
    print(" 启动前自检")
    print("=" * 56)
    if not check_data():
        return 3
    check_llm()
    if not check_browser():
        return 2
    print("=" * 56)
    return 0


if __name__ == "__main__":
    sys.exit(main())
