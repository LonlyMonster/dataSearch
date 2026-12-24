import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { RecordDetail } from '../src/RecordDetail';
import * as api from '../src/api';
import { displayValue, storedValue } from '../src/record-format';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test('keeps edits across groups and submits an explicit clear', async () => {
  vi.spyOn(api, 'request').mockImplementation(async (path) => {
    if (path.endsWith('/groups/patient_basic')) {
      return Response.json({ version: 1, items: [
        { fieldCode: 'col_027', displayName: '体重', kind: 'decimal', value: '68.200', options: {} },
      ] });
    }
    if (path.endsWith('/groups/hospitalization')) {
      return Response.json({ version: 1, items: [
        { fieldCode: 'col_013', displayName: '住院号', kind: 'text', value: 'H001', options: {}, required: true },
      ] });
    }
    if (path.includes('/history') || path.endsWith('/originals')) {
      return Response.json({ items: [], nextCursor: null });
    }
    return Response.json({ version: 1, hospitalNo: 'H001', name: '测试患者', groups: [
      { code: 'patient_basic', name: '患者基本信息', size: 1 },
      { code: 'hospitalization', name: '住院信息', size: 1 },
    ] });
  });
  const post = vi.spyOn(api, 'post').mockResolvedValue(Response.json({ id: 1, changed: 1, version: 2 }));
  const onSaved = vi.fn();
  render(<RecordDetail id={1} csrf="test" onBack={vi.fn()} onDirty={vi.fn()} onSaved={onSaved} onExpired={vi.fn()} />);
  const input = await screen.findByRole('textbox', { name: '体重' });
  expect(input).toHaveValue('68.200');
  fireEvent.change(input, { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: '住院信息' }));
  await screen.findByRole('textbox', { name: '住院号' });
  fireEvent.click(screen.getByRole('button', { name: '患者基本信息' }));
  expect(await screen.findByRole('textbox', { name: '体重' })).toHaveValue('');
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
  expect(post).toHaveBeenCalledWith('/api/records/1', { version: 1, values: { col_027: null } }, 'test', 'PATCH');
});

test('converts percentage display without changing precision', () => {
  expect(displayValue('0.9850', '0.00%')).toBe('98.50');
  expect(storedValue('98.500', '0.00%')).toBe('0.98500');
  expect(displayValue('-0.0001', '0.000%')).toBe('-0.01');
  expect(displayValue('68.200', '0.000')).toBe('68.200');
});
