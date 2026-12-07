"""End-to-end check of live mode against a local Showdown server.

Two bots battle; every battle message the bot "alice" receives is also fed to
a Watcher, exactly as a second connection to alice's account would receive
it. (A local server can't merge two connections of an unregistered name, so
the second connection is simulated.) Alice waits for each turn's advice, like
a person would. Checks: advice every turn, no failures, and nothing at all
gets past the watcher's send guard.

    scripts/start_showdown.sh &
    .venv/bin/python tests/integration/live_mirror.py [n_battles] [save_dir]
"""

import asyncio
import logging
import sys
from pathlib import Path

from poke_env import AccountConfiguration, LocalhostServerConfiguration
from poke_env.player import RandomPlayer

from vgc_meta.advisor.engine import Engine
from vgc_meta.config import BATTLE_FORMAT
from vgc_meta.live.watcher import Watcher

HERE = Path(__file__).parent


async def main(n_battles: int, save_dir: str | None) -> int:
    team_a = (HERE / "team_a.packed").read_text()
    team_b = (HERE / "team_b.packed").read_text()
    out: list[str] = []

    def emit(s: str) -> None:
        out.append(s)
        print(s, flush=True)

    with Engine() as engine:
        w = Watcher(my_team=team_a, engine=engine, samples=4, playout_turns=0, out=emit,
                    account_configuration=AccountConfiguration("alice", None),
                    server_configuration=LocalhostServerConfiguration, battle_format=BATTLE_FORMAT,
                    start_listening=False, save_dir=save_dir)
        sent: list[str] = []

        class RecordingSocket:
            async def send(self, s: str) -> None:
                sent.append(s)

        w.ps_client.websocket = RecordingSocket()  # anything past the guard lands here
        advised: dict[tuple[str, int], asyncio.Event] = {}
        missing: list[int] = []
        w.on_advice = lambda tag, turn: advised.setdefault((tag, turn), asyncio.Event()).set()

        class ThinkingPlayer(RandomPlayer):
            async def choose_move(self, battle):
                if not battle.teampreview and not any(battle.force_switch):
                    ev = advised.setdefault((battle.battle_tag, battle.turn), asyncio.Event())
                    try:
                        await asyncio.wait_for(ev.wait(), timeout=120)
                    except TimeoutError:
                        missing.append(battle.turn)
                return super().choose_move(battle)

        a = ThinkingPlayer(account_configuration=AccountConfiguration("alice", None), battle_format=BATTLE_FORMAT,
                           team=team_a, server_configuration=LocalhostServerConfiguration, accept_open_team_sheet=True)
        b = RandomPlayer(account_configuration=AccountConfiguration("bob", None), battle_format=BATTLE_FORMAT,
                         team=team_b, server_configuration=LocalhostServerConfiguration, accept_open_team_sheet=True)
        alice_handle = a.ps_client._handle_message

        async def mirror(message: str) -> None:
            # The watcher sees each message first; alice (who may be waiting for
            # advice while holding her battle lock) handles hers in the background.
            if message.startswith(">battle"):
                await w.ps_client._handle_message(message)
            asyncio.get_running_loop().create_task(alice_handle(message))

        a.ps_client._handle_message = mirror
        await asyncio.wait_for(a.battle_against(b, n_battles=n_battles), timeout=900)
        await asyncio.sleep(2)

    advice = sum("Recommended" in s for s in out)
    failures = sum("advisor failed" in s for s in out)
    print(f"\nbattles {a.n_finished_battles}, advice blocks {advice}, failures {failures}, "
          f"turns without advice {missing}, messages past the guard {sent}")
    ok = a.n_finished_battles == n_battles and advice > 0 and not failures and not missing and not sent
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    sys.exit(asyncio.run(main(n, sys.argv[2] if len(sys.argv) > 2 else None)))
