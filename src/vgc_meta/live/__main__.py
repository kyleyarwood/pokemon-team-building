"""Watch your Showdown battles and print advice every turn.

    python -m vgc_meta.live --team my_team.txt              # play.pokemonshowdown.com
    python -m vgc_meta.live --team my_team.txt --local      # local server on :8000

Your team file is a Showdown export of the team you're playing (the advisor
needs your exact stat points and natures). Credentials for the real server
come from .showdown_credentials.json ({"username": ..., "password": ...},
git-ignored) or the PS_USERNAME / PS_PASSWORD environment variables.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from poke_env import AccountConfiguration, LocalhostServerConfiguration, ShowdownServerConfiguration

from vgc_meta.advisor.engine import REPO, Engine
from vgc_meta.config import BATTLE_FORMAT
from vgc_meta.live.watcher import Watcher

CREDENTIALS = REPO / ".showdown_credentials.json"


def credentials(local: bool, username: str | None) -> AccountConfiguration:
    if local:
        return AccountConfiguration(username or "advisor", None)
    user, password = os.environ.get("PS_USERNAME"), os.environ.get("PS_PASSWORD")
    if CREDENTIALS.exists():
        data = json.loads(CREDENTIALS.read_text())
        user, password = data.get("username", user), data.get("password", password)
    if not user or not password:
        raise SystemExit(f"Put your Showdown login in {CREDENTIALS.name} or set PS_USERNAME/PS_PASSWORD.")
    return AccountConfiguration(user, password)


async def run(args) -> None:
    with Engine() as engine:
        watcher = Watcher(
            my_team=Path(args.team).read_text(),
            engine=engine,
            samples=args.samples,
            playout_turns=args.playout_turns,
            account_configuration=credentials(args.local, args.username),
            server_configuration=LocalhostServerConfiguration if args.local else ShowdownServerConfiguration,
            battle_format=args.format,
            save_dir=args.save_positions,
        )
        await watcher.ps_client.wait_for_login()
        print(f"Logged in as {watcher.username}. Watching for {args.format} battles; Ctrl-C to stop.")
        await asyncio.Event().wait()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", required=True, help="Showdown export of the team you're playing")
    ap.add_argument("--local", action="store_true", help="use the local server instead of the real one")
    ap.add_argument("--username", help="name to use on the local server")
    ap.add_argument("--format", default=BATTLE_FORMAT)
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--playout-turns", type=int, default=2)
    ap.add_argument("--save-positions", metavar="DIR", help="save each turn's position as JSON (for debugging)")
    args = ap.parse_args()
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
