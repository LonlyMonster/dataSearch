import { act, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import * as api from '../src/api';

test('expiry hides the workspace during a stalled check and preserves it after renewal', async () => {
  document.body.innerHTML = '<div id="root"></div>';
  vi.useFakeTimers();
  try {
    const session = { id: 2, username: 'test', role: 'user', csrfToken: 'token', remainingMs: 1500 };
    const delayed = Promise.withResolvers<Response>();
    const renewal = Promise.withResolvers<Response>();
    let initial = true;
    vi.spyOn(api, 'request').mockImplementation(async (path) => {
      if (path !== '/api/session') return Response.json({ items: [] });
      if (!initial) return renewal.promise;
      initial = false;
      return Response.json(session);
    });
    vi.spyOn(api, 'post').mockResolvedValue(Response.json({ items: [], total: 0 }));
    await act(async () => { await import('../src/main'); });
    const nav = screen.getByRole('navigation', { name: '工作区' });
    expect(nav).toBeVisible();
    document.dispatchEvent(new Event('visibilitychange'));
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(nav).not.toBeVisible();
    await act(async () => { renewal.resolve(Response.json({ ...session, remainingMs: 60000 })); });
    expect(nav).toBeVisible();

    // Simulate a suspended tab resuming after its deadline, before timers run.
    vi.mocked(api.request).mockReturnValueOnce(delayed.promise);
    vi.setSystemTime(Date.now() + 60_000);
    document.dispatchEvent(new Event('visibilitychange'));
    expect(nav).not.toBeVisible();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(document.body.hidden).toBe(false);
    expect(nav).not.toBeInTheDocument();
    await act(async () => { delayed.resolve(Response.json(session)); });
    expect(screen.queryByRole('navigation', { name: '工作区' })).toBeNull();
  } finally {
    vi.useRealTimers();
    vi.restoreAllMocks();
  }
});
