import {roundOne} from '../frontend/carcharge-target-v2.mjs';
let raw='';for await(const chunk of process.stdin)raw+=chunk;
process.stdout.write(JSON.stringify(JSON.parse(raw).map(roundOne)));
