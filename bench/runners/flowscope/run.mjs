// Reads JSON lines {id, sql, dialect, schema?} on stdin; writes JSON lines {id, result} or {id, error}.
import { createInterface } from "node:readline";
import * as fs from "@pondpilot/flowscope-core";

import { readFileSync } from "node:fs";
const wasmPath = new URL("./node_modules/@pondpilot/flowscope-core/dist/wasm/flowscope_wasm_bg.wasm", import.meta.url);
await fs.initWasm({ wasmUrl: { module_or_path: readFileSync(wasmPath) } });
const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of rl) {
  if (!line.trim()) continue;
  const req = JSON.parse(line);
  try {
    const request = { sql: req.sql, dialect: req.dialect, options: { enableColumnLineage: true } };
    if (req.schema) request.schema = req.schema;
    const result = await fs.analyzeSql(request);
    let split = null;
    try { split = await fs.splitStatements({ sql: req.sql, dialect: req.dialect }); } catch (e) { split = { error: String(e) }; }
    process.stdout.write(JSON.stringify({ id: req.id, result, split }) + "\n");
  } catch (e) {
    process.stdout.write(JSON.stringify({ id: req.id, error: String(e?.message ?? e) }) + "\n");
  }
}
