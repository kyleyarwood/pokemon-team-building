"""Watches your battles from a second connection to your account and prints advice.

The watcher never acts in a battle: every message it would send is dropped
unless it is the login command or a request to join a battle room as a viewer.
"""

import asyncio
import json
import logging
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from poke_env.battle import DoubleBattle, Move
from poke_env.player import Player

from vgc_meta.advisor.advise import advise, format_advice
from vgc_meta.advisor.engine import Engine
from vgc_meta.live.evidence import MoveInfo, SpeedBounds, TurnStart, update_bounds
from vgc_meta.live.species import match_species, to_id
from vgc_meta.live.state import build_position, switch_in_factory, turn_start

ALLOWED_COMMANDS = ("/trn ", "/join ")


def move_info(move_id: str) -> MoveInfo:
    try:
        m = Move(move_id, gen=9)
        return MoveInfo(m.priority, m.category.name == "STATUS", m.type.name, bool(m.heal) or bool(m.drain))
    except Exception:
        return MoveInfo(0, False, "", False)


@dataclass
class BattleNotes:
    sheets: dict[str, str] = field(default_factory=dict)  # role -> packed team sheet
    revealed_raw: list[tuple[str, str]] = field(default_factory=list)  # (role, species)
    events: dict[int, list[list[str]]] = field(default_factory=dict)  # turn -> protocol lines
    turn: int = 0
    starts: dict[int, TurnStart] = field(default_factory=dict)
    bounds: SpeedBounds = field(default_factory=SpeedBounds)
    their_sets: dict[str, dict] | None = None
    last_advised: int = 0
    warned_no_sheet: bool = False


class Watcher(Player):
    def __init__(
        self, *, my_team: str, engine: Engine, samples: int, playout_turns: int, out=print,
        save_dir: str | None = None, **kwargs,
    ):
        super().__init__(max_concurrent_battles=64, accept_open_team_sheet=False, **kwargs)
        self._my_team = my_team
        self._engine = engine
        self._engine_lock = threading.Lock()
        self._samples = samples
        self._playout_turns = playout_turns
        self._out = out
        self._notes: dict[str, BattleNotes] = {}
        self._finished: set[str] = set()
        self._joined: set[str] = set()
        self._my_ids = [to_id(s["species"]) for s in engine.parse_team(my_team)]
        self._save_dir = Path(save_dir) if save_dir else None
        if self._save_dir:
            self._save_dir.mkdir(parents=True, exist_ok=True)
        self._install_guard()

    # -- Safety: nothing but login and joining rooms ever leaves this client.
    def _install_guard(self) -> None:
        client = self.ps_client
        send = client.send_message
        original_handle = client._handle_message

        async def guarded_send(message: str, room: str = "", message_2: str | None = None):
            if room == "" and message.startswith(ALLOWED_COMMANDS) and message_2 is None:
                await send(message, room)
            else:
                logging.getLogger("watcher").debug("blocked outgoing message to %r: %s", room, message[:40])

        async def handle(message: str):
            if message.startswith("|updatesearch|"):
                await self._join_current_battles(message)
            await original_handle(message)

        client.send_message = guarded_send  # type: ignore[method-assign]
        client._handle_message = handle  # type: ignore[method-assign]

    async def _join_current_battles(self, message: str) -> None:
        try:
            games = (json.loads(message.split("|", 2)[2]).get("games") or {})
        except (json.JSONDecodeError, IndexError):
            return
        for room in games:
            if room.startswith("battle-") and room not in self._joined:
                self._joined.add(room)
                await self.ps_client.send_message(f"/join {room}")

    # -- Never choose anything; the human plays from their own client.
    async def _handle_battle_request(self, battle, maybe_default_order: bool = False):
        return None

    def choose_move(self, battle):  # pragma: no cover - never called
        raise RuntimeError("the watcher never chooses moves")

    async def _handle_battle_message(self, split_messages):
        tag = split_messages[0][0].lstrip(">")
        if tag in self._finished:
            return
        notes = self._notes.setdefault(tag, BattleNotes())
        for line in split_messages[1:]:
            if len(line) < 2:
                continue
            kind = line[1]
            if kind == "showteam" and len(line) > 3:
                notes.sheets[line[2]] = "|".join(line[3:])
            elif kind in ("switch", "drag", "replace") and len(line) > 3:
                notes.revealed_raw.append((line[2][:2], line[3].split(",")[0]))
            elif kind == "turn":
                notes.turn = int(line[2])
            notes.events.setdefault(notes.turn, []).append(line)
        try:
            await super()._handle_battle_message(split_messages)
        except Exception:
            logging.getLogger("watcher").exception("poke-env failed to parse a message in %s", tag)
        battle = self._battles.get(tag)
        if isinstance(battle, DoubleBattle):
            self._on_update(battle, notes)

    def _on_update(self, battle: DoubleBattle, notes: BattleNotes) -> None:
        if battle.finished:
            self._finished.add(battle.battle_tag)
            self._notes.pop(battle.battle_tag, None)
            self._out(f"\n=== {battle.battle_tag}: battle over ({'won' if battle.won else 'lost or tied'}) ===")
            return
        role = battle.player_role
        t = battle.turn
        if not role or t == 0 or t <= notes.last_advised:
            return
        req = battle.last_request or {}
        if req.get("wait") or req.get("teamPreview") or req.get("forceSwitch"):
            return
        their_role = "p2" if role == "p1" else "p1"
        if their_role not in notes.sheets:
            if not notes.warned_no_sheet:
                self._out(f"\n[{battle.battle_tag}] No open team sheet from the opponent, so no advice this game "
                          "(the advisor needs to know their moves and items).")
                notes.warned_no_sheet = True
            return
        if notes.their_sets is None:
            sets = self._engine.parse_team(notes.sheets[their_role])
            notes.their_sets = {to_id(s["species"]): s for s in sets}
        their_ids = list(notes.their_sets)

        # Learn from the turn that just ended, then record how this one starts.
        prev = notes.starts.get(t - 1)
        if prev is not None:
            make_state = switch_in_factory(battle, role, self._my_ids, their_ids, notes.their_sets)
            update_bounds(notes.bounds, prev, notes.events.get(t - 1, []), move_info, role, make_state)
        notes.starts[t] = turn_start(battle, role, self._my_ids, their_ids, notes.their_sets)
        notes.last_advised = t

        revealed = set()
        for r, species in notes.revealed_raw:
            if r == their_role:
                key, _ = match_species(species, their_ids)
                if key:
                    revealed.add(key)
        position = build_position(
            battle, self._my_team, self._my_ids, notes.sheets[their_role], their_ids,
            revealed, notes.bounds.as_evidence(), self.format,
        )
        if self._save_dir:
            debug = {
                "position": position,
                "turn_start": asdict(notes.starts[t]),
                "previous_turn_events": ["|".join(e) for e in notes.events.get(t - 1, [])],
                "active": [m.species if m else None for m in battle.active_pokemon],
                "opponent_active": [m.species if m else None for m in battle.opponent_active_pokemon],
            }
            path = self._save_dir / f"{battle.battle_tag}-turn{t:02d}.json"
            path.write_text(json.dumps(debug, indent=1, default=str))
        asyncio.get_running_loop().create_task(self._advise(battle, t, position))

    async def _advise(self, battle: DoubleBattle, turn: int, position: dict) -> None:
        def work():
            with self._engine_lock:
                if battle.turn != turn or battle.finished:
                    return None  # moved on while waiting for an earlier turn's advice
                return advise(self._engine, position, self._samples, self._playout_turns)
        try:
            result = await asyncio.to_thread(work)
            if result is None:
                return
        except Exception as e:
            self._out(f"\n[{battle.battle_tag}] turn {turn}: advisor failed: {e}")
            logging.getLogger("watcher").exception("advice failed; position: %s", json.dumps(position))
            return
        stale = " (the turn has already moved on)" if battle.turn != turn else ""
        self._out(f"\n=== {battle.battle_tag} - turn {turn}{stale} ===\n{format_advice(result)}")
        self.on_advice(battle.battle_tag, turn)

    def on_advice(self, battle_tag: str, turn: int) -> None:
        """Hook called after advice for a turn is printed (used by tests)."""
