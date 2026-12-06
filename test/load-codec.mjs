// Pulls the codec out of index.html so the app stays a single file and tests run on the shipped code.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const html = readFileSync(fileURLToPath(new URL('../index.html', import.meta.url)), 'utf8');
const match = html.match(/<script id="lumen-codec">([\s\S]*?)<\/script>/);
if (!match) throw new Error('Could not find <script id="lumen-codec"> in index.html');

const LumenCodec = new Function(`${match[1]}\nreturn LumenCodec;`)();
export default LumenCodec;
