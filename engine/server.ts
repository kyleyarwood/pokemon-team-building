/**
 * Line-delimited JSON over stdin/stdout, one request per line:
 *
 *   {"cmd": "setup", "position": {...}}
 *     -> {"ours": [JointAction], "theirs": [JointAction], "worlds": n}
 *   {"cmd": "eval", "cells": [[ourIdx, theirIdx], ...], "samples": k}
 *     -> {"values": [number, ...]}   (mean over worlds by weight, k seeds each)
 *
 * The same seeds are reused for every cell (common random numbers), so
 * differences between cells reflect the choices, not luck.
 */
import readline from 'node:readline';
import {buildWorlds, type Position} from './position.ts';
import {enumerateActions, simulateCell, type JointAction} from './actions.ts';

let snapshots: string[] = [];
let weights: number[] = [];
let ours: JointAction[] = [];
let theirs: JointAction[] = [];

function handle(req: any): unknown {
	switch (req.cmd) {
	case 'setup': {
		const pos = req.position as Position;
		({snapshots, weights} = buildWorlds(pos));
		ours = enumerateActions(snapshots[0], 'p1');
		theirs = enumerateActions(snapshots[0], 'p2');
		return {ours, theirs, worlds: snapshots.length};
	}
	case 'eval': {
		const samples: number = req.samples ?? 4;
		const values = (req.cells as [number, number][]).map(([r, c]) => {
			let total = 0;
			for (const [w, snap] of snapshots.entries()) {
				let sum = 0;
				for (let s = 1; s <= samples; s++) sum += simulateCell(snap, ours[r].choice, theirs[c].choice, s);
				total += weights[w] * sum / samples;
			}
			return total;
		});
		return {values};
	}
	default:
		throw new Error(`unknown cmd ${req.cmd}`);
	}
}

const rl = readline.createInterface({input: process.stdin});
rl.on('line', line => {
	if (!line.trim()) return;
	let out: unknown;
	try {
		out = handle(JSON.parse(line));
	} catch (e: any) {
		out = {error: String(e?.stack ?? e)};
	}
	process.stdout.write(JSON.stringify(out) + '\n');
});
