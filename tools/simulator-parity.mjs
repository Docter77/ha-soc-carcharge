// Offline stdin/stdout harness, no HA connection.
import {evaluate} from '../frontend/carcharge-simulator-v7.mjs';
let raw='';for await(const chunk of process.stdin)raw+=chunk;
process.stdout.write(JSON.stringify(JSON.parse(raw).map(r=>evaluate(r.config,r.snapshot,r.memory_before))));
