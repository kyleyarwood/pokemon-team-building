/**
 * Guesses at the opponent's hidden stat spreads.
 *
 * With Open Team Sheets we know species, moves, items and abilities, but not
 * stat points or natures. For each opposing set we generate a handful of
 * common spread archetypes, drop the ones contradicted by evidence (so far:
 * bounds on the Speed stat inferred from move order), and sample complete
 * opposing teams ("worlds") from what is left.
 *
 * Champions stats at level 50: HP = base + 75 + SP, others = base + 20 + SP,
 * then ×1.1 / ×0.9 for the nature (truncated). Max 32 SP per stat, 66 total.
 */
import {Sim, PRNG} from './showdown.ts';

type StatID = 'hp' | 'atk' | 'def' | 'spa' | 'spd' | 'spe';
type Spread = {name: string; prior: number; evs: Partial<Record<StatID, number>>; nature: string};

export interface Evidence {
	/** Bounds on this Pokémon's unmodified Speed stat. */
	min_speed?: number;
	max_speed?: number;
}

const dex = () => Sim.Dex.mod('champions');
const toID = (s: string) => ('' + s).toLowerCase().replace(/[^a-z0-9]+/g, '');

export function champStat(base: number, stat: StatID, sp: number, natureName: string): number {
	if (stat === 'hp') return base + 75 + sp;
	let v = base + 20 + sp;
	const nature = dex().natures.get(natureName);
	if (nature.plus === stat) v = Math.floor(v * 110 / 100);
	else if (nature.minus === stat) v = Math.floor(v * 90 / 100);
	return v;
}

function offense(set: any): 'atk' | 'spa' {
	let phys = 0;
	let spec = 0;
	for (const m of set.moves ?? []) {
		const move = dex().moves.get(m);
		if (move.category === 'Physical') phys++;
		else if (move.category === 'Special') spec++;
	}
	return phys >= spec ? 'atk' : 'spa';
}

/** Common spread archetypes for one set, with rough prior weights. */
export function candidateSpreads(set: any): Spread[] {
	const species = dex().species.get(set.species);
	const off = offense(set);
	const other = off === 'atk' ? 'spa' : 'atk';
	const hasTR = (set.moves ?? []).some((m: string) => toID(m) === 'trickroom');
	const slow = species.baseStats.spe <= 70;
	const nat = (plus: StatID, minus: StatID) =>
		dex().natures.all().find((n: any) => n.plus === plus && n.minus === minus)!.name;

	const spreads: Spread[] = [
		{name: 'fast attacker (+Spe)', prior: 0.2, evs: {hp: 2, [off]: 32, spe: 32}, nature: nat('spe', other)},
		{name: 'fast attacker (+Off)', prior: 0.15, evs: {hp: 2, [off]: 32, spe: 32}, nature: nat(off, other)},
		{name: 'bulky attacker', prior: 0.2, evs: {hp: 32, [off]: 32, def: 2}, nature: nat(off, other)},
		{name: 'balanced', prior: 0.15, evs: {hp: 32, [off]: 16, spe: 16, def: 2}, nature: nat(off, other)},
		{name: 'bulky (physically defensive)', prior: 0.075, evs: {hp: 32, def: 32, spd: 2}, nature: nat('def', other)},
		{name: 'bulky (specially defensive)', prior: 0.075, evs: {hp: 32, spd: 32, def: 2}, nature: nat('spd', other)},
	];
	const trPrior = hasTR || slow ? 0.15 : 0.03;
	spreads.push({name: 'Trick Room (min Spe)', prior: trPrior, evs: {hp: 32, [off]: 32, def: 2}, nature: nat(off, 'spe')});
	return spreads;
}

export function speedOf(set: any, spread: Spread): number {
	const species = dex().species.get(set.species);
	return champStat(species.baseStats.spe, 'spe', spread.evs.spe ?? 0, spread.nature);
}

/**
 * Spreads consistent with the evidence. If none fit (the evidence was wrong, or
 * the spread is unusual), keep the ones that miss the bounds by the least.
 */
export function filterSpreads(set: any, spreads: Spread[], ev?: Evidence): {spreads: Spread[]; consistent: boolean} {
	if (!ev || (ev.min_speed === undefined && ev.max_speed === undefined)) return {spreads, consistent: true};
	const miss = (s: Spread) => {
		const v = speedOf(set, s);
		return Math.max(0, (ev.min_speed ?? -Infinity) - v, v - (ev.max_speed ?? Infinity));
	};
	const ok = spreads.filter(s => miss(s) === 0);
	if (ok.length) return {spreads: ok, consistent: true};
	const least = Math.min(...spreads.map(miss));
	return {spreads: spreads.filter(s => miss(s) === least), consistent: false};
}

export interface OpponentInfo {
	/** Their full team sheet (usually 6 sets, no spreads). */
	sets: any[];
	/** Species already seen in this game; they are certainly among the 4 brought. */
	revealed?: string[];
	/** Evidence per species. A set that already has stat points is used as given. */
	evidence?: Record<string, Evidence>;
}

export interface SampledWorlds {
	worlds: {weight: number; team: any[]}[];
	/** Per species: the spread archetypes still considered possible. */
	summary: Record<string, {possible: string[]; speed_range: [number, number]; consistent: boolean}>;
}

/** Samples `n` complete opposing teams of 4 from the team sheet and the evidence. */
export function sampleWorlds(info: OpponentInfo, n: number, seed = 7): SampledWorlds {
	const prng = new PRNG(`${seed},${seed * 3},${seed * 5},${seed * 11}`);
	const sets = info.sets;
	const revealed = new Set((info.revealed ?? []).map(toID));
	const key = (s: any) => toID(s.species);
	const evidence: Record<string, Evidence> = {};
	for (const [k, v] of Object.entries(info.evidence ?? {})) evidence[toID(k)] = v;

	const options = new Map<string, Spread[]>();
	const summary: SampledWorlds['summary'] = {};
	for (const set of sets) {
		const hasSpread = set.evs && Object.values(set.evs).some((v: any) => v > 0);
		const all = hasSpread ? [{name: 'given', prior: 1, evs: set.evs, nature: set.nature}] : candidateSpreads(set);
		const {spreads, consistent} = filterSpreads(set, all, evidence[key(set)]);
		options.set(key(set), spreads);
		const speeds = spreads.map(s => speedOf(set, s));
		summary[set.species] = {
			possible: spreads.map(s => s.name),
			speed_range: [Math.min(...speeds), Math.max(...speeds)],
			consistent,
		};
	}

	const pick = <T>(items: T[], weight: (t: T) => number): T => {
		const total = items.reduce((a, t) => a + weight(t), 0);
		let r = prng.random() * total;
		for (const t of items) if ((r -= weight(t)) <= 0) return t;
		return items[items.length - 1];
	};

	const known = sets.filter(s => revealed.has(key(s)));
	const unknown = sets.filter(s => !revealed.has(key(s)));
	const worlds = [];
	for (let i = 0; i < n; i++) {
		const pool = [...unknown];
		const team = [...known];
		while (team.length < Math.min(4, sets.length)) {
			team.push(...pool.splice(Math.floor(prng.random() * pool.length), 1));
		}
		worlds.push({
			weight: 1,
			team: team.map(set => {
				const spread = pick(options.get(key(set))!, s => s.prior);
				const evs = {hp: 0, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, ...spread.evs};
				return {...set, evs, nature: spread.nature, unrevealed: !revealed.has(key(set))};
			}),
		});
	}
	return {worlds, summary};
}
