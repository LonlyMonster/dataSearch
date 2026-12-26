import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { DraftEditor, DraftList } from '../src/Drafts';
import * as api from '../src/api';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const session: api.Session = {
  csrfToken: 'token', id: 1, username: 'admin', remainingMs: 1800000, role: 'admin', mustChange: false,
};
const draft = {
  version: 1, values: { col_013: '001' }, revisions: {}, errors: {}, editor: 'admin',
  updated: '2026-01-01T10:00:00Z', groups: [
    { code: 'patient_basic', name: '患者基本信息', items: [{ fieldCode: 'col_002', displayName: '姓名', kind: 'text' }] },
    { code: 'hospitalization', name: '住院信息', items: [{ fieldCode: 'col_013', displayName: '住院号', kind: 'text' }] },
  ],
};

test('saves on navigation and submits the latest edit', async () => {
  vi.spyOn(api, 'request').mockResolvedValue(Response.json(draft));
  const post = vi.spyOn(api, 'post')
    .mockResolvedValueOnce(Response.json({ ...draft, version: 2, values: { ...draft.values, col_002: '甲' } }))
    .mockResolvedValueOnce(Response.json({ ...draft, version: 3, values: { col_013: '002', col_002: '甲' } }))
    .mockResolvedValueOnce(Response.json({ hospitalNo: '002' }));
  const submitted = vi.fn();
  render(<DraftEditor session={session} id={1} onExpired={vi.fn()} submitted={submitted} onDirty={vi.fn()} back={vi.fn()} />);
  fireEvent.change(await screen.findByLabelText('姓名'), { target: { value: '甲' } });
  fireEvent.click(screen.getByRole('button', { name: /住院信息/ }));
  fireEvent.change(await screen.findByLabelText('住院号'), { target: { value: '002' } });
  fireEvent.click(screen.getByRole('button', { name: '最终提交' }));
  await waitFor(() => expect(submitted).toHaveBeenCalledWith('002'));
  expect(post.mock.calls.map(([path]) => path)).toEqual([
    '/api/drafts/1/groups/patient_basic', '/api/drafts/1/groups/hospitalization', '/api/drafts/1/submit?version=3',
  ]);
});

test('keeps the current input after failed autosave and retries on return', async () => {
  vi.spyOn(api, 'request').mockResolvedValue(Response.json(draft));
  vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('保存失败')).mockResolvedValueOnce(Response.json(draft));
  const back = vi.fn();
  render(<DraftEditor session={session} id={1} onExpired={vi.fn()} submitted={vi.fn()} onDirty={vi.fn()} back={back} />);
  fireEvent.change(await screen.findByLabelText('姓名'), { target: { value: '乙' } });
  fireEvent.click(screen.getByText('返回草稿列表'));
  await screen.findByText('保存失败');
  expect(screen.getByLabelText('姓名')).toHaveValue('乙');
  expect(back).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText('返回草稿列表'));
  await waitFor(() => expect(back).toHaveBeenCalledOnce());
});

test('checks hospital number and opens an existing personal draft', async () => {
  vi.spyOn(api, 'post').mockResolvedValueOnce(Response.json({ items: [], total: 0 }))
    .mockResolvedValueOnce(Response.json({ message: '已有同号草稿', draftId: 3 }));
  const open = vi.fn();
  render(<DraftList session={session} fields={[]} onExpired={vi.fn()} open={open} />);
  fireEvent.click(await screen.findByRole('button', { name: '新建草稿' }));
  const number = screen.getByLabelText('住院号（必填）');
  fireEvent.change(number, { target: { value: '003' } });
  fireEvent.blur(number);
  fireEvent.click(await screen.findByText('继续录入'));
  expect(open).toHaveBeenCalledWith(3);
});
