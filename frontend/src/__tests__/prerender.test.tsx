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

vi.mock('../hooks/warmServer', () => ({ warmServer: vi.fn() }));

beforeAll(() => {
  Element.prototype.scrollTo = vi.fn();
});

it('puts the landing page in the HTML, and React takes it over without re-rendering it', async () => {
  const root = document.createElement('div');
  root.innerHTML = renderLanding();
  document.body.append(root);
  const heading = root.querySelector('h1');
  expect(heading).toHaveTextContent('Overdue invoices, chased automatically.');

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
  expect(root.querySelector('h1')).toBe(heading);
});
