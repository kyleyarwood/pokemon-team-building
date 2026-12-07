/** Loads the local Showdown checkout's compiled simulator (SHOWDOWN_DIR overrides the path). */
import {createRequire} from 'node:module';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const require = createRequire(import.meta.url);
const SHOWDOWN = process.env.SHOWDOWN_DIR ??
	path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'showdown');
export const Sim = require(path.join(SHOWDOWN, 'dist', 'sim'));
export const {PRNG} = require(path.join(SHOWDOWN, 'dist', 'sim', 'prng'));
