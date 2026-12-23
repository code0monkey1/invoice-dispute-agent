import { expect, it, vi } from 'vitest';
import { reloadOnMissingChunk } from '../reloadOnMissingChunk';

it('reloads once when a screen from an older build is gone, and never loops', () => {
  const reload = vi.fn();
  reloadOnMissingChunk(reload);
  window.dispatchEvent(new Event('vite:preloadError'));
  window.dispatchEvent(new Event('vite:preloadError'));
  expect(reload).toHaveBeenCalledTimes(1);
});
