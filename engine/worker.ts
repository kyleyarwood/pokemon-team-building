/** Simulation worker: holds the current position's snapshots and evaluates cells. */
import {parentPort} from 'node:worker_threads';
import {simulateCell, type JointAction} from './actions.ts';

let snapshots: string[] = [];
let weights: number[] = [];
let ours: JointAction[] = [];
let theirs: JointAction[] = [];

parentPort!.on('message', (msg: any) => {
	try {
		if (msg.cmd === 'setup') {
			({snapshots, weights, ours, theirs} = msg);
			parentPort!.postMessage({id: msg.id, ok: true});
		} else if (msg.cmd === 'eval') {
			const values = (msg.cells as [number, number][]).map(([r, c]) => {
				let total = 0;
				for (const [w, snap] of snapshots.entries()) {
					let sum = 0;
					for (let s = 1; s <= msg.samples; s++) {
						sum += simulateCell(snap, ours[r].choice, theirs[c].choice, s, msg.playoutTurns);
					}
					total += weights[w] * sum / msg.samples;
				}
				return total;
			});
			parentPort!.postMessage({id: msg.id, values});
		}
	} catch (e: any) {
		parentPort!.postMessage({id: msg.id, error: String(e?.stack ?? e)});
	}
});
