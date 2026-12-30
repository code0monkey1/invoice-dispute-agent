import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { StrictMode } from 'react';
import { act } from '@testing-library/react';
import { hydrateRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { beforeAll, expect, it, vi } from 'vitest';
import App from '../App';
import { AuthProvider } from '../contexts/AuthContext';
import { renderLanding } from '../prerender';
import { createQueryClient } from '../queryClient';
import { whenIdle } from '../whenIdle';

vi.mock('../hooks/warmServer', () => ({ warmServer: vi.fn() }));

beforeAll(() => {
  Element.prototype.scrollTo = vi.fn();
});

it('puts the landing page in the HTML, and React takes it over without re-rendering it', async () => {
  const root = document.createElement('div');
  root.innerHTML = renderLanding();
  document.body.append(root);
  const heading = root.querySelector('h2');
  expect(heading).toHaveTextContent(/Stop chasing\.\s*Start recovering\./);

  // Only the active walkthrough scene is mounted in the initial SSR HTML.
  expect(root.textContent).toContain('Drop your invoice PDF here');
  expect(root.textContent).not.toContain('CLIENT PUSHBACK RECEIVED');
  expect(root.textContent).not.toContain('Close the loop only when you are satisfied.');

  const onRecoverableError = vi.fn();
  await act(async () => {
    hydrateRoot(
      root,
      <StrictMode>
        <QueryClientProvider client={createQueryClient()}>
          <BrowserRouter>
            <AuthProvider><App /></AuthProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </StrictMode>,
      { onRecoverableError },
    );
  });
  expect(onRecoverableError).not.toHaveBeenCalled();
  expect(root.querySelector('h2')).toBe(heading);
});

it('preloads the hero presenter image and inlines critical CSS during prerender', () => {
  const indexHtml = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8');
  expect(indexHtml).toMatch(/<link[^>]*rel="preload"[^>]*as="image"[^>]*href="\/presenter\/woman-happy\.jpg"[^>]*fetchpriority="high"/);

  const prerenderScript = readFileSync(resolve(process.cwd(), 'scripts/prerender.mjs'), 'utf8');
  expect(prerenderScript).toContain('<style>');
  expect(prerenderScript).toContain('rel="stylesheet"');
});

it('waits for window load before scheduling idle prefetch work', () => {
  const originalReadyState = Object.getOwnPropertyDescriptor(document, 'readyState');
  const task = vi.fn();
  vi.useFakeTimers();
  try {
    Object.defineProperty(document, 'readyState', { configurable: true, get: () => 'interactive' });
    const cancel = whenIdle(task);
    vi.advanceTimersByTime(5000);
    expect(task).not.toHaveBeenCalled();

    window.dispatchEvent(new Event('load'));
    vi.advanceTimersByTime(1500);
    expect(task).toHaveBeenCalledTimes(1);
    cancel();
  } finally {
    vi.useRealTimers();
    if (originalReadyState) Object.defineProperty(document, 'readyState', originalReadyState);
  }
});
