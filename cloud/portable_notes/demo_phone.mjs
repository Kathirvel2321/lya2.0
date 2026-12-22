import {rehearse} from './rehearse.mjs';

if (process.argv.length !== 2) throw Error('This offline rehearsal accepts no arguments.');
console.log(JSON.stringify(await rehearse({phoneChanges: true}), null, 2));
