/**
 * A fast rule-of-thumb policy used to play out the turns after the one being
 * decided: each active Pokémon uses the move with the best rough damage
 * estimate (with a little randomness), Mega Evolves when it can, and never
 * switches voluntarily. Forced switches pick the healthiest benched Pokémon.
 */

const SPREAD = new Set(['allAdjacentFoes', 'allAdjacent']);
const SINGLE = new Set(['normal', 'any', 'adjacentFoe', 'randomNormal']);

function estimateDamage(battle: any, attacker: any, move: any, target: any): number {
	if (!target || target.fainted || target.hp <= 0) return 0;
	if (!battle.dex.getImmunity(move, target)) return 0;
	const physical = move.category === 'Physical';
	// Boosted but unmodified stats: ability/item modifiers run event handlers that
	// expect a move in progress, and a rough estimate doesn't need them.
	const atk = attacker.getStat(physical ? 'atk' : 'spa', false, true);
	const def = target.getStat(physical ? 'def' : 'spd', false, true);
	const bp = move.basePower || 60; // variable-power moves report 0
	const stab = attacker.hasType(move.type) ? 1.5 : 1;
	const eff = 2 ** battle.dex.getEffectiveness(move, target);
	const raw = ((2 * attacker.level / 5 + 2) * bp * atk / def / 50 + 2) * stab * eff * (move.accuracy === true ? 1 : move.accuracy / 100);
	const dealt = Math.min(raw, target.hp) / target.maxhp;
	return dealt + (raw >= target.hp ? 0.3 : 0); // bonus for a likely KO
}

function moveScore(battle: any, side: any, slot: number, moveId: string, targetSlot: number | null): number {
	const mon = side.active[slot];
	const move = battle.dex.moves.get(moveId);
	if (move.category === 'Status') return 0.05;
	if (SPREAD.has(move.target)) {
		let s = 0;
		for (const foe of side.foe.active) s += 0.75 * estimateDamage(battle, mon, move, foe);
		if (move.target === 'allAdjacent') s -= 0.75 * estimateDamage(battle, mon, move, side.active[1 - slot]);
		return s;
	}
	if (targetSlot === null) return estimateDamage(battle, mon, move, side.foe.active.find((f: any) => f && !f.fainted));
	return estimateDamage(battle, mon, move, side.foe.active[targetSlot]);
}

/** Picks and submits a choice for one side at a move request. */
function chooseMoves(battle: any, side: any) {
	const req = side.activeRequest;
	const parts: string[] = [];
	let megaUsed = false;
	for (const [slot, mon] of side.active.entries()) {
		const ar = req.active?.[slot];
		if (!mon || mon.fainted || !ar) {
			parts.push('pass');
			continue;
		}
		let best = '';
		let bestScore = -Infinity;
		for (const [i, m] of ar.moves.entries()) {
			if (m.disabled) continue;
			const targets: (number | null)[] = SINGLE.has(m.target) ?
				side.foe.active.map((f: any, fi: number) => (f && !f.fainted ? fi : -1)).filter((fi: number) => fi >= 0) :
				[null];
			if (!targets.length) targets.push(null);
			for (const t of targets) {
				// Small random jitter so playouts don't all follow one line.
				const score = moveScore(battle, side, slot, m.id, t) + 0.05 * battle.prng.random();
				if (score > bestScore) {
					bestScore = score;
					best = `move ${i + 1}${t !== null && SINGLE.has(m.target) ? ` ${t + 1}` : ''}`;
				}
			}
		}
		if (best && ar.canMegaEvo && !megaUsed) {
			best += ' mega';
			megaUsed = true;
		}
		parts.push(best || 'default');
	}
	if (!side.choose(parts.join(', '))) {
		side.clearChoice();
		side.autoChoose();
	}
}

function chooseSwitches(side: any) {
	const req = side.activeRequest;
	const taken = new Set<number>();
	const parts: string[] = [];
	for (const [slot, forced] of (req.forceSwitch as boolean[]).entries()) {
		if (!forced) {
			parts.push('pass');
			continue;
		}
		let best = -1;
		for (const [pi, p] of side.pokemon.entries()) {
			if (pi < side.active.length || p.fainted || taken.has(pi)) continue;
			if (best < 0 || p.hp / p.maxhp > side.pokemon[best].hp / side.pokemon[best].maxhp) best = pi;
		}
		if (best < 0) {
			parts.push('pass');
		} else {
			taken.add(best);
			parts.push(`switch ${best + 1}`);
		}
		void slot;
	}
	if (!side.choose(parts.join(', '))) {
		side.clearChoice();
		side.autoChoose();
	}
}

/** Advances the battle by up to `turns` turns using the rule-of-thumb policy. */
export function playout(battle: any, turns: number) {
	const target = battle.turn + turns;
	let guard = 0;
	while (!battle.ended && battle.turn < target && guard++ < turns * 4 + 4) {
		for (const side of battle.sides) {
			if (side.isChoiceDone() || !side.activeRequest || side.activeRequest.wait) continue;
			if (battle.requestState === 'switch') chooseSwitches(side);
			else chooseMoves(battle, side);
		}
		if (battle.allChoicesDone()) battle.commitChoices();
	}
}
