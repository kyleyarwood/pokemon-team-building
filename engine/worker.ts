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
			// Sample s uses the world at the cumulative-weight point (s - 0.5) / samples,
			// so worlds are covered in proportion to their weight.
			const worldOf: number[] = [];
			for (let s = 0; s < msg.samples; s++) {
				let u = (s + 0.5) / msg.samples;
				let w = 0;
				while (w < weights.length - 1 && (u -= weights[w]) > 0) w++;
				worldOf.push(w);
			}
			const values = (msg.cells as [number, number][]).map(([r, c]) => {
				let sum = 0;
				for (let s = 0; s < msg.samples; s++) {
					sum += simulateCell(snapshots[worldOf[s]], ours[r].choice, theirs[c].choice, s + 1, msg.playoutTurns);
				}
				return sum / msg.samples;
			});
			parentPort!.postMessage({id: msg.id, values});
		}
	} catch (e: any) {
		parentPort!.postMessage({id: msg.id, error: String(e?.stack ?? e)});
	}
});
