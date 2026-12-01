import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {Script} from 'node:vm';
const html=readFileSync(fileURLToPath(new URL('../keratoconus_theses.html',import.meta.url)),'utf8');
const blocks=[...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)];
if(!blocks.length)throw new Error('No inline JavaScript found');
for(let i=0;i<blocks.length;i++)new Script(blocks[i][1],{filename:`inline-${i+1}.js`});
console.log(`JavaScript syntax OK (${blocks.length} inline script blocks). This does not test browser behaviour.`);
