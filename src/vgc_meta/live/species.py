"""Matching species names seen in battle (including Mega forms) to team-sheet entries."""

import re


def to_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def match_species(seen: str, sheet_ids: list[str]) -> tuple[str | None, bool]:
    """Returns (team-sheet id, is_mega) for a species seen in battle.

    "Lopunny-Mega" matches sheet entry "Lopunny" and is a Mega; forms that are
    on the sheet themselves (e.g. "Ursaluna-Bloodmoon") match exactly.
    """
    sid = to_id(seen)
    if sid in sheet_ids:
        return sid, False
    prefixes = [k for k in sheet_ids if sid.startswith(k)]
    if not prefixes:
        return None, False
    key = max(prefixes, key=len)
    return key, sid[len(key):].startswith("mega")
