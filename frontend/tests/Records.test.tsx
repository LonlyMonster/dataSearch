import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { Records } from '../src/Records';
import * as api from '../src/api';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test('shows import and export in the header and the result total to the left of pagination', async () => {
  const search = vi.fn().mockResolvedValue({ items: [], total: 128 });
  const onImport = vi.fn();
  const onExport = vi.fn().mockResolvedValue(undefined);
  render(<Records search={search} fields={[]} onImport={onImport} onExport={onExport} />);
  const result = await screen.findByText('128', { selector: 'strong' });
  const footer = result.closest('footer')!;
  expect(footer.firstElementChild).toContainElement(result);
  expect(within(footer).getByRole('navigation', { name: '查询结果分页' })).toBeInTheDocument();

  const actions = screen.getByRole('button', { name: '导入 Excel' }).parentElement!;
  const [importButton, exportButton] = within(actions).getAllByRole('button');
  expect(importButton).toHaveTextContent('导入 Excel');
  expect(importButton).toHaveClass('cds--btn--primary');
  expect(exportButton).toHaveTextContent('导出 Excel');
  expect(exportButton).toHaveClass('cds--btn--secondary');
  fireEvent.click(importButton);
  expect(onImport).toHaveBeenCalledOnce();

  fireEvent.change(screen.getByLabelText('全局关键字'), { target: { value: 'H0001' } });
  fireEvent.click(screen.getByRole('button', { name: '查询' }));
  await screen.findByText('128', { selector: 'strong' });
  fireEvent.click(exportButton);
  expect(onExport).toHaveBeenCalledWith(expect.objectContaining({ keyword: 'H0001', page: 1 }));
});

test('sends both endpoints of a numeric range as exact strings', async () => {
  const search = vi.fn().mockResolvedValue({ items: [], total: 0 });
  render(<Records search={search} fields={[{ fieldCode: 'col_027', displayName: '体重', kind: 'decimal' }]}
    onImport={vi.fn()} />);
  fireEvent.click(screen.getByRole('button', { name: '组合筛选' }));
  fireEvent.change(screen.getByLabelText('字段'), { target: { value: 'col_027' } });
  fireEvent.change(screen.getByLabelText('条件'), { target: { value: 'between' } });
  fireEvent.change(screen.getByLabelText('下限'), { target: { value: '68.200' } });
  fireEvent.change(screen.getByLabelText('上限'), { target: { value: '70.00' } });
  fireEvent.click(screen.getByRole('button', { name: '添加条件' }));
  fireEvent.click(screen.getByRole('button', { name: '查询' }));
  await screen.findByText('没有符合当前筛选条件的记录');
  expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
    filters: [{ fieldCode: 'col_027', operator: 'between', value: ['68.200', '70.00'] }],
  }));
});

test('saves a named query and reapplies its conditions from the dropdown', async () => {
  const entry = {
    id: 4, name: '手术日查询',
    conditions: { keyword: '测试', surgeryDateFrom: '2026-01-05', surgeryDateTo: null,
      filters: [{ fieldCode: 'col_027', operator: 'gte', value: '60.00' }],
      sortDirection: 'desc', sortField: 'col_016' },
  };
  const post = vi.spyOn(api, 'post').mockResolvedValue(Response.json(entry));
  vi.spyOn(api, 'request').mockResolvedValue(Response.json({ items: [entry] }));
  const search = vi.fn().mockResolvedValue({ items: [], total: 0 });
  render(<Records csrf="test" search={search}
    fields={[{ fieldCode: 'col_027', displayName: '体重', kind: 'decimal' }]} onImport={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('全局关键字'), { target: { value: '测试' } });
  fireEvent.click(screen.getByRole('button', { name: '另存为常用查询' }));
  fireEvent.change(screen.getByLabelText('常用查询名称'), { target: { value: '手术日查询' } });
  fireEvent.click(screen.getByRole('button', { name: '确认', exact: true }));
  expect(await screen.findByText('已保存「手术日查询」')).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith('/api/saved-queries', {
    name: '手术日查询', conditions: expect.objectContaining({ keyword: '测试' }),
  }, 'test');
  fireEvent.click(screen.getByRole('button', { name: '清除全部' }));
  fireEvent.click(screen.getByRole('button', { name: '常用查询', exact: true }));
  fireEvent.click(await screen.findByRole('button', { name: '手术日查询' }));
  expect(screen.getByLabelText('全局关键字')).toHaveValue('测试');
  expect(screen.getByLabelText('手术日期开始')).toHaveValue('2026-01-05');
  expect(screen.getByRole('button', { name: '移除筛选条件 1' })).toHaveTextContent('体重 大于等于 60.00');
  expect(screen.queryByText(/常用查询 · 手术日查询/)).not.toBeInTheDocument();
  expect(search).toHaveBeenLastCalledWith(expect.objectContaining({ ...entry.conditions, page: 1 }));
  const request = vi.mocked(api.request);
  request.mockResolvedValueOnce(Response.json({ items: [entry] }));
  fireEvent.click(screen.getByRole('button', { name: '常用查询', exact: true }));
  fireEvent.click(await screen.findByRole('button', { name: '删除常用查询 手术日查询' }));
  request.mockResolvedValueOnce(new Response(null, { status: 204 }));
  fireEvent.click(screen.getByRole('button', { name: '确认删除' }));
  expect(await screen.findByText('已删除「手术日查询」')).toBeInTheDocument();
  expect(request).toHaveBeenCalledWith('/api/saved-queries/4', {
    method: 'DELETE', headers: { 'X-CSRF-Token': 'test' },
  });
  expect(screen.getByLabelText('全局关键字')).toHaveValue('测试');
});
