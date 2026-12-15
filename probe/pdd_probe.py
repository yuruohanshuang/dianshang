"""Synthetic test frame summaries for the original checks."""
import json
import os
from pathlib import Path


def find_chrome():
    for folder in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        for exe in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            path = Path(os.environ.get(folder, ".")) / exe
            if path.is_file():
                return str(path)
    return None


def looks_like_message(payload):
    try:
        data = json.loads(payload)
    except (ValueError, TypeError):
        return False
    return isinstance(data, dict) and "content" in data and bool(data.get("msg_id") or data.get("session_id"))


def analyze(recorder, duration):
    data = recorder.snapshot()
    frames = (frame for ws in data["websockets"].values() for frame in ws["frames"])
    return {
        "duration": duration,
        "candidates": [{"keys": sorted(json.loads(frame["payload"]))} for frame in frames
                       if frame["dir"] == "in" and looks_like_message(frame["payload"])],
        "msg_apis": [res for res in data["responses"] if "/chat/" in res["url"]],
    }
