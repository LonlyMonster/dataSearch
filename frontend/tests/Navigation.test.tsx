import { screen, within } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import * as api from '../src/api';

test('ordinary users see only the records menu and can export', async () => {
  document.body.innerHTML = '<div id="root"></div>';
  vi.spyOn(api, 'request').mockImplementation(async (path) => {
    if (path === '/api/session') return Response.json({
      id: 2, username: 'test', role: 'user', csrfToken: 'token', remainingMs: 1800000,
    });
    return Response.json({ items: [] });
  });
  vi.spyOn(api, 'post').mockResolvedValue(Response.json({ items: [], total: 0 }));
  await import('../src/main');
  const nav = await screen.findByRole('navigation', { name: '工作区' });
  expect(within(nav).getAllByRole('button').map((button) => button.textContent)).toEqual(['住院记录']);
  expect(await screen.findByRole('button', { name: '导出 Excel' })).toBeVisible();
});
