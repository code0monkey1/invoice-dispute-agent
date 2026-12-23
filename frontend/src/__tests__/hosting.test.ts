/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, it } from 'vitest';

const app = readFileSync(resolve(process.cwd(), 'src/App.tsx'), 'utf8');
const vercel = JSON.parse(readFileSync(resolve(process.cwd(), '../vercel.json'), 'utf8'));

it('serves every app route from the CDN, not the Python server', () => {
  const routes = [...app.matchAll(/<Route path="([^"]+)"/g)].map((m) => m[1]).filter((path) => path !== '/');
  expect(routes.length).toBeGreaterThan(0);
  expect(vercel.rewrites.map((r: { source: string }) => r.source).sort()).toEqual(routes.sort());
});
