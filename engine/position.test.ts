import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {buildWorlds} from './position.ts';
import {enumerateActions} from './actions.ts';
import {Sim} from './showdown.ts';

const base = JSON.parse(fs.readFileSync(new URL('../examples/position.json', import.meta.url), 'utf8'));

test('an empty left slot keeps the right-hand Pokémon active and able to act', () => {
	const pos = structuredClone(base);
	const [left, right] = pos.them.active;
	pos.them.active = [null, right];
	pos.them.pokemon = {[left]: {hp_fraction: 0}};
	const {snapshots} = buildWorlds(pos);
	const battle = Sim.Battle.fromJSON(snapshots[0]);
	assert.ok(battle.p2.active[0].fainted, 'left slot should be fainted');
	assert.equal(battle.p2.active[1].species.name, right);
	assert.ok(!battle.p2.active[1].fainted);
	const theirs = enumerateActions(snapshots[0], 'p2');
	assert.ok(theirs.length > 1, `expected real options, got ${theirs.map(a => a.choice).join('; ')}`);
	assert.ok(theirs.every(a => a.choice.startsWith('pass, ')));
});

test('HP, status and boosts are applied to the right Pokémon', () => {
	const pos = structuredClone(base);
	const right = pos.them.active[1];
	pos.them.pokemon = {[right]: {hp_fraction: 0.5, status: 'brn', boosts: {atk: 2}}};
	const battle = Sim.Battle.fromJSON(buildWorlds(pos).snapshots[0]);
	const mon = battle.p2.active[1];
	assert.equal(mon.species.name, right);
	assert.equal(mon.hp, Math.round(mon.maxhp / 2));
	assert.equal(mon.status, 'brn');
	assert.equal(mon.boosts.atk, 2);
});
