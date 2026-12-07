/**
 * Builds a Showdown Battle that matches a described mid-battle position.
 *
 * The opponent's exact build is hidden, so a position comes with one or more
 * "worlds": complete guesses at the opposing sets (moves/items/abilities are
 * known from Open Team Sheets, spreads are sampled). Each world becomes its own
 * Battle, snapshotted to JSON so it can be cloned cheaply for every simulation.
 */
import {createRequire} from 'node:module';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const require = createRequire(import.meta.url);
const SHOWDOWN = process.env.SHOWDOWN_DIR ??
	path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'showdown');
export const Sim = require(path.join(SHOWDOWN, 'dist', 'sim'));
export const {PRNG} = require(path.join(SHOWDOWN, 'dist', 'sim', 'prng'));

type Boosts = Partial<Record<'atk' | 'def' | 'spa' | 'spd' | 'spe' | 'accuracy' | 'evasion', number>>;

export interface PokemonState {
	/** Absolute HP. Used if given; otherwise hp_fraction. */
	hp?: number;
	/** Fraction of max HP, 0..1 (all you see of an opponent's HP). */
	hp_fraction?: number;
	/** Major status: brn, par, slp, frz, psn, tox. */
	status?: string;
	boosts?: Boosts;
	/** Current item; "" if it was consumed or knocked off. Omit if unchanged. */
	item?: string;
	/** Already mega evolved. */
	mega?: boolean;
	/** Turns on the field so far; 0 means it just came in (Fake Out works). */
	turns_active?: number;
	/** Used a protecting move last turn (next one may fail). */
	protected_last_turn?: boolean;
}

export interface SideState {
	/** The 4 Pokémon brought to this game, as Showdown set objects. */
	team: any[];
	/** Species in each active slot, left then right; null for an empty slot. */
	active: (string | null)[];
	/** State per Pokémon, keyed by species as written in its set. */
	pokemon?: Record<string, PokemonState>;
	/** Side conditions and turns remaining, e.g. {"tailwind": 3, "reflect": 5}. */
	conditions?: Record<string, number>;
	/** A Pokémon on this side has already mega evolved this game. */
	mega_used?: boolean;
}

export interface World {
	weight?: number;
	/** The opponent's 4 sets in this world. */
	team: any[];
}

export interface Position {
	format: string;
	us: SideState;
	them: Omit<SideState, 'team'> & {worlds: World[]};
	field?: {
		weather?: string;
		weather_turns?: number;
		terrain?: string;
		terrain_turns?: number;
		/** Pseudo-weathers such as {"trickroom": 3}. */
		pseudo?: Record<string, number>;
	};
}

const toID = (s: string) => ('' + s).toLowerCase().replace(/[^a-z0-9]+/g, '');

function orderTeam(side: SideState | (Omit<SideState, 'team'> & {team: any[]})) {
	const actives = side.active.filter((s): s is string => !!s).map(toID);
	const key = (set: any) => toID(set.species || set.name);
	const missing = actives.filter(a => !side.team.some(s => key(s) === a));
	if (missing.length) throw new Error(`active Pokémon not in team: ${missing.join(', ')}`);
	// Actives lead, in slot order, so that team preview puts them on the field.
	const ordered = [
		...actives.map(a => side.team.find(s => key(s) === a)),
		...side.team.filter(s => !actives.includes(key(s))),
	];
	return ordered.map(s => ({...s, level: s.level ?? 50}));
}

function applySide(battle: any, side: any, state: SideState | Position['them']) {
	const byKey = new Map<string, PokemonState>();
	for (const [k, v] of Object.entries(state.pokemon ?? {})) byKey.set(toID(k), v);

	// An empty active slot means that Pokémon has fainted with no replacement.
	const emptySlots = state.active.map((s, i) => (s ? -1 : i)).filter(i => i >= 0);

	for (const mon of side.pokemon) {
		const st = byKey.get(toID(mon.set.species));
		if (st?.mega) {
			battle.actions.runMegaEvo(mon);
		}
		if (st) {
			const hp = st.hp ?? (st.hp_fraction !== undefined ? Math.round(st.hp_fraction * mon.maxhp) : mon.hp);
			if (hp <= 0) {
				faint(mon);
			} else {
				mon.hp = Math.min(hp, mon.maxhp);
			}
			if (st.status && mon.hp > 0) mon.setStatus(st.status, null, null, true);
			if (st.boosts) Object.assign(mon.boosts, st.boosts);
			if (st.item !== undefined) mon.item = toID(st.item);
			if (mon.isActive) {
				const turns = st.turns_active ?? 1;
				mon.activeTurns = turns;
				mon.activeMoveActions = turns;
			}
			if (st.protected_last_turn) mon.addVolatile('stall');
		} else if (mon.isActive) {
			mon.activeTurns = 1;
			mon.activeMoveActions = 1;
		}
	}
	for (const i of emptySlots) faint(side.active[i]);

	if (state.mega_used) for (const mon of side.pokemon) mon.canMegaEvo = false;

	for (const [cond, turns] of Object.entries(state.conditions ?? {})) {
		side.addSideCondition(cond, 'debug');
		const s = side.sideConditions[toID(cond)];
		if (s && turns) s.duration = turns;
	}
}

function faint(mon: any) {
	mon.hp = 0;
	mon.fainted = true;
	mon.status = 'fnt' as any;
	mon.switchFlag = false;
}

function applyField(battle: any, field: Position['field']) {
	if (!field) return;
	if (field.weather) {
		battle.field.setWeather(field.weather, 'debug');
		if (field.weather_turns) battle.field.weatherState.duration = field.weather_turns;
	}
	if (field.terrain) {
		battle.field.setTerrain(field.terrain, 'debug');
		if (field.terrain_turns) battle.field.terrainState.duration = field.terrain_turns;
	}
	for (const [pw, turns] of Object.entries(field.pseudo ?? {})) {
		battle.field.addPseudoWeather(pw, 'debug');
		const s = battle.field.pseudoWeather[toID(pw)];
		if (s && turns) s.duration = turns;
	}
}

/** Builds one Battle per world, positioned at the start of a turn, and returns JSON snapshots. */
export function buildWorlds(pos: Position): {snapshots: string[]; weights: number[]} {
	const snapshots: string[] = [];
	const weights: number[] = [];
	const usTeam = orderTeam(pos.us);
	for (const world of pos.them.worlds) {
		const themTeam = orderTeam({...pos.them, team: world.team});
		const battle = new Sim.Battle({formatid: pos.format, seed: '1,2,3,4'});
		battle.setPlayer('p1', {name: 'us', team: usTeam});
		battle.setPlayer('p2', {name: 'them', team: themTeam});
		battle.choose('p1', 'team 1234');
		battle.choose('p2', 'team 1234');
		if (battle.requestState !== 'move') {
			throw new Error(`expected a move request after team preview, got ${battle.requestState}`);
		}
		applySide(battle, battle.p1, pos.us);
		applySide(battle, battle.p2, pos.them);
		applyField(battle, pos.field);
		battle.makeRequest('move');
		battle.log = [];
		snapshots.push(JSON.stringify(battle.toJSON()));
		weights.push(world.weight ?? 1);
	}
	const total = weights.reduce((a, b) => a + b, 0);
	return {snapshots, weights: weights.map(w => w / total)};
}
