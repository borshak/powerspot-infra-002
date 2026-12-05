import { parse } from 'posecode-parser';
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
const dir = process.argv[2], out = process.argv[3];
const res = {};
for (const f of readdirSync(dir).filter(f => f.endsWith('.posecode'))) {
  const r = parse(readFileSync(`${dir}/${f}`, 'utf8'));
  res[f] = { ir: r.ir, warnings: r.warnings, errors: r.errors };
}
writeFileSync(out, JSON.stringify(res, null, 1));
