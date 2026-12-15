"""Compatibility launcher. All real messages go through the same bridge."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.launcher import main

if __name__ == "__main__":
    if "--status" in sys.argv:
        from app.pdd.bridge import main as bridge
        raise SystemExit(bridge(["status"]))
    raise SystemExit(main(["--shop", *["--auto-send" if a == "--send" else a for a in sys.argv[1:]]]))
