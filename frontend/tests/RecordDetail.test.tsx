import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { RecordDetail } from '../src/RecordDetail';
import * as api from '../src/api';
import { displayValue, storedValue } from '../src/record-format';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test('read-only details keep groups without requesting history or rendering save', async () => {
  const request = vi.spyOn(api, 'request').mockImplementation(async (path) =>
    path.endsWith('/groups/basic') ? Response.json({ version: 1, items: [
      { fieldCode: 'col_002', displayName: '姓名', kind: 'text', value: '测试' },
      { fieldCode: 'col_016', displayName: '入院日期', kind: 'date', value: '2026-01-01' },
      { fieldCode: 'col_005', displayName: '手术种类', kind: 'enum', value: '1', options: { '1': '测试' } },
    ] }) : Response.json({ version: 1, hospitalNo: '001', groups: [{ code: 'basic', name: '基本信息' }] }));
  render(<RecordDetail readOnly id={1} csrf="test" onBack={vi.fn()} onDirty={vi.fn()}
    onSaved={vi.fn()} onExpired={vi.fn()} />);
  expect(await screen.findByLabelText('姓名')).toHaveAttribute('readonly');
  expect(screen.getByLabelText('入院日期')).toHaveAttribute('readonly');
  expect(screen.getByLabelText('手术种类')).toBeDisabled();
  expect(screen.queryByText('保存修改')).not.toBeInTheDocument();
  expect(request.mock.calls.map(([path]) => path)).toEqual(['/api/records/1', '/api/records/1/groups/basic']);
});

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
    if (path.includes('/history')) {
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

test('shows expanded current fields without template numbering or a version control', async () => {
  const field = { fieldCode: 'col_063', displayName: 'TSH', subgroup: '甲状腺功能' };
  vi.spyOn(api, 'request').mockImplementation(async (path) => {
    if (path.endsWith('/groups/preop_labs')) return Response.json({ version: 1, items: [
      { ...field, kind: 'text', value: '2.4', options: {} },
      { fieldCode: 'col_064', displayName: 'T3', subgroup: '甲状腺功能', kind: 'text', value: '1.2', options: {} },
      { fieldCode: 'col_019', displayName: 'A6.1住院天数（天）', kind: 'text', value: '10', options: {} },
      { fieldCode: 'col_021', displayName: 'A7. 性别', kind: 'text', value: '女', options: {} },
    ] });
    if (path.includes('/history')) return Response.json({ items: [{
      id: 1, fieldName: 'TSH', oldValue: '2.0', newValue: '2.4', source: 'import', batchId: 1,
      changedAt: '2026-12-26 08:00:00', importFilename: '复核.xlsx',
    }], nextCursor: null });
    return Response.json({ version: 1, hospitalNo: 'H001', name: '测试患者',
      groups: [{ code: 'preop_labs', name: '术前检验', size: 2 }] });
  });
  render(<RecordDetail id={1} csrf="test" onBack={vi.fn()} onDirty={vi.fn()} onSaved={vi.fn()} onExpired={vi.fn()} />);
  expect((await screen.findByText('甲状腺功能')).closest('details')).toHaveAttribute('open');
  expect(screen.getByRole('textbox', { name: 'TSH' })).toHaveValue('2.4');
  expect(screen.getByRole('textbox', { name: 'T3' })).toHaveValue('1.2');
  expect(screen.getByRole('textbox', { name: '住院天数（天）' }).closest('details')).toBeNull();
  expect(screen.getByRole('textbox', { name: '性别' })).toHaveValue('女');
  expect(screen.queryByText(/版本/)).not.toBeInTheDocument();
  expect(await screen.findByText('导入文件 复核.xlsx')).toBeVisible();
});
