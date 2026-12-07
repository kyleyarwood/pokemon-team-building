"""Client for the Node turn-simulation engine (engine/server.ts)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
NODE22_BIN = Path(os.environ.get("NODE22_BIN", "/opt/homebrew/opt/node@22/bin"))


def _node() -> str:
    if (NODE22_BIN / "node").exists():
        return str(NODE22_BIN / "node")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("node not found; set NODE22_BIN to a Node >= 22.18 bin directory")
    return node


class Engine:
    """One engine process. setup() a position, then eval() payoff cells."""

    def __init__(self) -> None:
        self._proc = subprocess.Popen(
            [_node(), "--no-warnings", str(REPO / "engine" / "server.ts")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

    def _call(self, request: dict) -> dict:
        assert self._proc.stdin and self._proc.stdout
        self._proc.stdin.write(json.dumps(request) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise RuntimeError("engine exited unexpectedly")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(f"engine error: {reply['error']}")
        return reply

    def setup(self, position: dict, samples: int = 4) -> dict:
        """Loads a position. With a team sheet, `samples` opponent worlds are drawn."""
        return self._call({"cmd": "setup", "position": position, "samples": samples})

    def eval(self, cells: list[tuple[int, int]], samples: int, playout_turns: int = 0) -> list[float]:
        if not cells:
            return []
        request = {"cmd": "eval", "cells": [list(c) for c in cells], "samples": samples, "playout_turns": playout_turns}
        return self._call(request)["values"]

    def parse_team(self, text: str) -> list[dict]:
        """Showdown export or packed team text -> set dicts."""
        return self._call({"cmd": "parse_team", "text": text})["sets"]

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.stdin.close()  # type: ignore[union-attr]
            self._proc.wait(timeout=5)

    def __enter__(self) -> "Engine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
