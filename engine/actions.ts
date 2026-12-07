/**
 * Enumerates each side's legal joint actions for a turn and scores the result
 * of simulating one (our action, their action) pair.
 */
import {Sim, PRNG} from './showdown.ts';
import {playout} from './policy.ts';

export interface JointAction {
	/** Showdown choice string, e.g. "move 1 2 mega, switch 3". */
	choice: string;
	/** One readable description per active slot. */
	labels: string[];
}

interface SlotOption {
	choice: string;
	label: string;
	switchTo?: number;
	mega?: boolean;
}

// Targets a single foe (or, rarely usefully, the ally; we skip the ally).
const FOE_TARGETED = new Set(['normal', 'any', 'adjacentFoe']);

function slotOptions(battle: any, side: any, slot: number): SlotOption[] {
	const mon = side.active[slot];
	const req = side.activeRequest?.active?.[slot];
	if (!mon || mon.fainted || !req) return [{choice: 'pass', label: 'nothing (fainted)'}];

	const foes = side.foe.active;
	const options: SlotOption[] = [];
	const name = mon.species.name;
	for (const [i, m] of req.moves.entries()) {
		if (m.disabled) continue;
		const moveName = battle.dex.moves.get(m.id).name;
		const targets: [string, string][] = [];
		if (FOE_TARGETED.has(m.target)) {
			for (const [fi, foe] of foes.entries()) {
				if (foe && !foe.fainted) targets.push([` ${fi + 1}`, ` → ${foe.species.name}`]);
			}
			// Every foe fainted: the move still has to be chosen, Showdown retargets it.
			if (!targets.length) targets.push([' 1', '']);
		} else if (m.target === 'adjacentAlly' || m.target === 'adjacentAllyOrSelf') {
			const ally = side.active[1 - slot];
			if (ally && !ally.fainted) targets.push([` -${2 - slot}`, ` → ${ally.species.name} (ally)`]);
			if (m.target === 'adjacentAllyOrSelf') targets.push([` -${slot + 1}`, ' → self']);
			if (!targets.length) continue;
		} else {
			targets.push(['', '']);
		}
		for (const [t, tl] of targets) {
			options.push({choice: `move ${i + 1}${t}`, label: `${name}: ${moveName}${tl}`});
			if (req.canMegaEvo) {
				options.push({choice: `move ${i + 1}${t} mega`, label: `${name}: Mega Evolve + ${moveName}${tl}`, mega: true});
			}
		}
	}
	if (!req.trapped && !req.maybeTrapped) {
		for (const [pi, p] of side.pokemon.entries()) {
			if (pi < side.active.length || p.fainted) continue;
			// Which of the opponent's unseen Pokémon sits here differs between worlds.
			const target = p.set.unrevealed ? 'an unrevealed Pokémon' : p.species.name;
			options.push({choice: `switch ${pi + 1}`, label: `${name}: switch to ${target}`, switchTo: pi});
		}
	}
	return options;
}

/** All legal joint actions for one side, checked against Showdown's own validation. */
export function enumerateActions(snapshot: string, sideId: 'p1' | 'p2'): JointAction[] {
	const battle = Sim.Battle.fromJSON(snapshot);
	const side = battle[sideId];
	const perSlot = side.active.map((_: unknown, i: number) => slotOptions(battle, side, i));
	const joint: JointAction[] = [];
	const combine = (i: number, picked: SlotOption[]) => {
		if (i === perSlot.length) {
			if (picked.filter(o => o.mega).length > 1) return;
			const switches = picked.filter(o => o.switchTo !== undefined).map(o => o.switchTo);
			if (new Set(switches).size !== switches.length) return;
			const choice = picked.map(o => o.choice).join(', ');
			const ok = side.choose(choice);
			side.clearChoice();
			if (ok) joint.push({choice, labels: picked.filter(o => o.choice !== 'pass').map(o => o.label)});
			return;
		}
		for (const o of perSlot[i]) combine(i + 1, [...picked, o]);
	};
	combine(0, []);
	return joint;
}

const STATUS_PENALTY: Record<string, number> = {slp: 0.25, frz: 0.3, par: 0.15, brn: 0.12, tox: 0.12, psn: 0.06};

function sideScore(side: any): number {
	let score = 0;
	for (const mon of side.pokemon) {
		if (mon.fainted || mon.hp <= 0) continue;
		score += 0.4 + 0.6 * (mon.hp / mon.maxhp);
		score -= STATUS_PENALTY[mon.status] ?? 0;
		if (mon.isActive) {
			for (const [stat, b] of Object.entries(mon.boosts as Record<string, number>)) {
				if (stat === 'accuracy' || stat === 'evasion') continue;
				score += 0.04 * Math.sign(b) * Math.min(Math.abs(b), 3);
			}
		}
	}
	for (const cond of ['tailwind', 'reflect', 'lightscreen', 'auroraveil']) {
		if (side.sideConditions[cond]) score += 0.1 * (side.sideConditions[cond].duration ?? 1) / 4;
	}
	return score;
}

/**
 * Position value from our side's view, in [-1, 1]. A first, hand-written
 * heuristic: remaining HP, Pokémon alive, status, boosts and screens/tailwind.
 */
export function evaluate(battle: any): number {
	if (battle.ended) return battle.winner === 'us' ? 1 : battle.winner === 'them' ? -1 : 0;
	const n = Math.max(battle.p1.pokemon.length, battle.p2.pokemon.length);
	const v = (sideScore(battle.p1) - sideScore(battle.p2)) / n;
	return Math.max(-0.99, Math.min(0.99, v));
}

/**
 * Simulates the decided turn with the given choices and seed, then plays out
 * `playoutTurns` more turns with the rule-of-thumb policy, and returns the
 * value of where the battle ends up.
 */
export function simulateCell(snapshot: string, ours: string, theirs: string, seed: number, playoutTurns = 0): number {
	const battle = Sim.Battle.fromJSON(snapshot);
	battle.prng = new PRNG(`${seed},${seed * 7 + 1},${seed * 13 + 2},${seed * 31 + 3}`);
	if (!battle.choose('p1', ours)) throw new Error(`our choice rejected: ${ours}: ${battle.p1.choice.error}`);
	if (!battle.choose('p2', theirs)) throw new Error(`their choice rejected: ${theirs}: ${battle.p2.choice.error}`);
	if (playoutTurns > 0) playout(battle, playoutTurns);
	return evaluate(battle);
}
