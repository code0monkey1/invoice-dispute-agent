/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, it } from 'vitest';

const vercelConfig = JSON.parse(readFileSync(resolve(process.cwd(), '../vercel.json'), 'utf8'));
const { rewrites } = vercelConfig;

function serviceFor(path: string): string {
  const match = rewrites.find((r: { source: string }) => new RegExp(`^${r.source}$`).test(path));
  return match.destination.service;
}

it('serves pages from the CDN and only the API from Python', () => {
  for (const path of ['/', '/dashboard', '/invoice/abc', '/generate-invoice', '/auth/google/callback', '/assets/index.js']) {
    expect(serviceFor(path)).toBe('frontend');
  }
  for (const path of ['/api/health', '/api/email/inbound', '/docs']) {
    expect(serviceFor(path)).toBe('backend');
  }
});

it('sets immutable cache headers for hashed assets and static landing media', () => {
  const routes: Array<{ src?: string; headers?: Record<string, string> }> = vercelConfig.services.frontend.routes;
  const cacheHeaderFor = (path: string) =>
    routes.find((r) => r.src && r.headers?.['Cache-Control'] && new RegExp(`^${r.src}$`).test(path))?.headers?.['Cache-Control'];

  expect(cacheHeaderFor('/assets/index-abc.js')).toContain('immutable');
  expect(cacheHeaderFor('/presenter/woman-happy.jpg')).toContain('immutable');
  expect(cacheHeaderFor('/favicon.svg')).toContain('immutable');
});
