/**
 * Line-delimited JSON over stdin/stdout, one request per line, answered in order:
 *
 *   {"cmd": "setup", "position": {...}, "samples": k}
 *     -> {"ours": [JointAction], "theirs": [JointAction], "worlds": n, "threads": t, "belief": {...}}
 *   {"cmd": "eval", "cells": [[ourIdx, theirIdx], ...], "samples": k, "playout_turns": d}
 *     -> {"values": [number, ...]}
 *   {"cmd": "parse_team", "text": "<export or packed team>"}
 *     -> {"sets": [set, ...]}
 *
 * Each value is the mean of k seeded simulations, each in one of the worlds
 * (guesses at the opponent's hidden builds; k worlds are sampled when the
 * position gives a team sheet): the decided turn, then d more turns played by
 * the rule-of-thumb policy. The same
 * seeds are used for every cell (common random numbers), so differences
 * between cells reflect the choices, not luck. Cells are spread over a pool of
 * worker threads (ENGINE_THREADS, default: one per CPU core).
 */
import os from 'node:os';
import readline from 'node:readline';
import {Worker} from 'node:worker_threads';
import {buildWorlds, parseTeam, type Position} from './position.ts';
import {enumerateActions} from './actions.ts';

const THREADS = Number(process.env.ENGINE_THREADS) || os.availableParallelism();
const workers = Array.from({length: THREADS}, () => new Worker(new URL('./worker.ts', import.meta.url)));
let nextId = 0;
const pending = new Map<number, {resolve: (v: any) => void; reject: (e: Error) => void}>();
for (const w of workers) {
	w.on('message', (msg: any) => {
		const p = pending.get(msg.id)!;
		pending.delete(msg.id);
		if (msg.error) p.reject(new Error(msg.error));
		else p.resolve(msg);
	});
}

function send(w: Worker, msg: object): Promise<any> {
	const id = nextId++;
	return new Promise((resolve, reject) => {
		pending.set(id, {resolve, reject});
		w.postMessage({...msg, id});
	});
}

async function handle(req: any): Promise<unknown> {
	switch (req.cmd) {
	case 'setup': {
		const {snapshots, weights, belief} = buildWorlds(req.position as Position, req.samples ?? 4);
		const ours = enumerateActions(snapshots[0], 'p1');
		const theirs = enumerateActions(snapshots[0], 'p2');
		await Promise.all(workers.map(w => send(w, {cmd: 'setup', snapshots, weights, ours, theirs})));
		return {ours, theirs, worlds: snapshots.length, threads: THREADS, belief: belief ?? null};
	}
	case 'parse_team':
		// Export or packed team text -> set objects.
		return {sets: parseTeam(req.text)};
	case 'eval': {
		const cells: [number, number][] = req.cells;
		// Several small chunks per worker so fast and slow cores finish together.
		const chunkSize = Math.max(1, Math.ceil(cells.length / (THREADS * 4)));
		const chunks: [number, number][][] = [];
		for (let i = 0; i < cells.length; i += chunkSize) chunks.push(cells.slice(i, i + chunkSize));
		const results: number[][] = new Array(chunks.length);
		let next = 0;
		await Promise.all(workers.map(async w => {
			while (next < chunks.length) {
				const i = next++;
				const reply = await send(w, {
					cmd: 'eval', cells: chunks[i], samples: req.samples ?? 4, playoutTurns: req.playout_turns ?? 0,
				});
				results[i] = reply.values;
			}
		}));
		return {values: results.flat()};
	}
	default:
		throw new Error(`unknown cmd ${req.cmd}`);
	}
}

// Requests are handled strictly one at a time, in arrival order.
let queue: Promise<void> = Promise.resolve();
const rl = readline.createInterface({input: process.stdin});
rl.on('line', line => {
	if (!line.trim()) return;
	queue = queue.then(async () => {
		let out: unknown;
		try {
			out = await handle(JSON.parse(line));
		} catch (e: any) {
			out = {error: String(e?.stack ?? e)};
		}
		process.stdout.write(JSON.stringify(out) + '\n');
	});
});
rl.on('close', () => {
	void queue.then(() => Promise.all(workers.map(w => w.terminate())));
});
