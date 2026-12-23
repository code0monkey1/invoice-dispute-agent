/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, it } from 'vitest';

const { rewrites } = JSON.parse(readFileSync(resolve(process.cwd(), '../vercel.json'), 'utf8'));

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
