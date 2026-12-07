import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Sim} from './showdown.ts';
import {candidateSpreads, champStat, filterSpreads, sampleWorlds, speedOf} from './belief.ts';

const FORMAT = 'gen9championsvgc2026regmd';
const sheet = [
	{species: 'Decidueye', item: 'Life Orb', ability: 'Overgrow', moves: ['Leaf Storm', 'Spirit Shackle', 'Protect', 'Brave Bird']},
	{species: 'Azumarill', item: 'Sitrus Berry', ability: 'Huge Power', moves: ['Play Rough', 'Aqua Jet', 'Belly Drum', 'Protect']},
	{species: 'Jolteon', item: 'Focus Sash', ability: 'Volt Absorb', moves: ['Thunderbolt', 'Shadow Ball', 'Protect', 'Thunder Wave']},
	{species: 'Talonflame', item: 'Sharp Beak', ability: 'Gale Wings', moves: ['Brave Bird', 'Flare Blitz', 'Tailwind', 'Protect']},
	{species: 'Manectric', item: 'Manectite', ability: 'Intimidate', moves: ['Thunderbolt', 'Overheat', 'Snarl', 'Protect']},
	{species: 'Thievul', item: 'Choice Scarf', ability: 'Stakeout', moves: ['Foul Play', 'Snarl', 'Parting Shot', 'Taunt']},
];

test('stat formula matches Showdown for every candidate spread', () => {
	for (const set of sheet) {
		for (const spread of candidateSpreads(set)) {
			const evs = {hp: 0, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, ...spread.evs};
			const team = Array.from({length: 4}, (_, i) => ({...sheet[i], level: 50}));
			team[0] = {...set, evs, nature: spread.nature, level: 50};
			const battle = new Sim.Battle({formatid: FORMAT, seed: '1,2,3,4'});
			battle.setPlayer('p1', {team});
			battle.setPlayer('p2', {team: sheet.slice(0, 4).map(s => ({...s, level: 50}))});
			const mon = battle.p1.pokemon[0];
			const species = Sim.Dex.mod('champions').species.get(set.species);
			for (const stat of ['hp', 'atk', 'def', 'spa', 'spd', 'spe'] as const) {
				const ours = champStat(species.baseStats[stat], stat, evs[stat], spread.nature);
				const real = stat === 'hp' ? mon.maxhp : mon.storedStats[stat];
				assert.equal(ours, real, `${set.species} ${spread.name} ${stat}`);
			}
			const total = Object.values(evs).reduce((a, b) => a + b, 0);
			assert.ok(total <= 66, `${set.species} ${spread.name} uses ${total} stat points`);
		}
	}
});

test('speed evidence narrows spreads, and contradictions fall back to the closest', () => {
	const set = sheet[0];
	const all = candidateSpreads(set);
	const fast = filterSpreads(set, all, {min_speed: 125});
	assert.ok(fast.consistent);
	assert.ok(fast.spreads.length > 0 && fast.spreads.length < all.length);
	for (const s of fast.spreads) assert.ok(speedOf(set, s) >= 125);

	const impossible = filterSpreads(set, all, {min_speed: 500});
	assert.equal(impossible.consistent, false);
	const best = Math.max(...all.map(s => speedOf(set, s)));
	for (const s of impossible.spreads) assert.equal(speedOf(set, s), best);
});

test('sampled worlds keep revealed Pokémon and fill the rest from the sheet', () => {
	const {worlds} = sampleWorlds({sets: sheet, revealed: ['Decidueye', 'Azumarill']}, 20);
	for (const w of worlds) {
		assert.equal(w.team.length, 4);
		const names = w.team.map((s: any) => s.species);
		assert.ok(names.includes('Decidueye') && names.includes('Azumarill'));
		assert.equal(new Set(names).size, 4);
	}
});
