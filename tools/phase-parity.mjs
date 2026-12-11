import {phasePlan} from '../frontend/carcharge-phase-v1.mjs';
let raw='';for await(const chunk of process.stdin)raw+=chunk;
process.stdout.write(JSON.stringify(JSON.parse(raw).map(r=>phasePlan(r.config,r.memory,r.input))));
