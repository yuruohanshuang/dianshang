"""原轮询入口，统一接到新消息队列。默认只生成，不发送。"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.pdd.bridge import main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--port", type=int, default=9222)
    args = parser.parse_args()
    os.environ["PDD_AUTO_SEND"] = "1" if args.send else "0"
    os.environ["PDD_CDP_URL"] = f"http://127.0.0.1:{args.port}"
    raise SystemExit(main(["run"] + (["--once"] if args.once else []) +
                          ([] if args.send else ["--dry-run"])))
