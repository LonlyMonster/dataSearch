import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { Records } from '../src/Records';
import * as api from '../src/api';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test('ordinary users can configure and export results without import or creation actions', async () => {
  const onExport = vi.fn().mockResolvedValue(undefined);
  render(<Records admin={false} fields={[]} search={async () => ({ items: [], total: 0 })} onExport={onExport} />);
  await screen.findByText('尚无住院记录');
  expect(screen.queryByText('导入 Excel')).not.toBeInTheDocument();
  expect(screen.queryByText('新增住院信息')).not.toBeInTheDocument();
  expect(screen.getByText('导出设置')).toBeEnabled();
  fireEvent.click(screen.getByText('导出 Excel'));
  await waitFor(() => expect(onExport).toHaveBeenCalledOnce());
});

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
  const [importButton, exportSettingsButton, exportButton] = within(actions).getAllByRole('button');
  expect(importButton).toHaveTextContent('导入 Excel');
  expect(importButton).toHaveClass('cds--btn--primary');
  expect(exportSettingsButton).toHaveTextContent('导出设置');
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

test('selects export fields, saves a named combination, and applies a saved combination', async () => {
  const settings = {
    fields: [
      { code: 'col_002', name: '姓名', group: '患者基本信息' },
      { code: 'col_013', name: '住院号', group: '住院信息' },
    ],
    presets: [{ id: 1, name: '住院编号', fieldCodes: ['col_013'] }],
  };
  const request = vi.spyOn(api, 'request').mockImplementation(async (path) => path.endsWith('/presets/1')
    ? new Response(null, { status: 204 }) : Response.json(settings));
  const save = vi.spyOn(api, 'post').mockResolvedValue(Response.json({
    id: 2, name: '患者编号', fieldCodes: ['col_002', 'col_013'],
  }));
  const onExport = vi.fn().mockResolvedValue(undefined);
  render(<Records search={vi.fn().mockResolvedValue({ items: [], total: 0 })} fields={[]} csrf="test"
    onImport={vi.fn()} onExport={onExport} />);

  fireEvent.click(screen.getByRole('button', { name: '导出设置' }));
  fireEvent.change(await screen.findByLabelText('常用导出字段'), { target: { value: '1' } });
  expect(screen.getByText('已选 1 个字段')).toBeInTheDocument();
  expect(await screen.findByRole('group', { name: '可导出字段' })).toBeVisible();
  expect(screen.getByRole('radio', { name: /自选字段/ })).toBeChecked();
  expect(screen.getAllByRole('checkbox')[0]).toHaveAccessibleName('住院信息 / 住院号');
  fireEvent.click(screen.getByRole('button', { name: '删除组合' }));
  fireEvent.click(screen.getByRole('button', { name: '取消删除' }));
  expect(request).not.toHaveBeenCalledWith('/api/export-settings/presets/1', expect.anything());
  fireEvent.click(screen.getByRole('button', { name: '删除组合' }));
  fireEvent.click(within(screen.getByRole('group', { name: '删除常用导出组合' }))
    .getByRole('button', { name: '确认删除' }));
  expect(await screen.findByText('已删除「住院编号」')).toBeInTheDocument();
  expect(request).toHaveBeenCalledWith('/api/export-settings/presets/1', {
    method: 'DELETE', headers: { 'X-CSRF-Token': 'test' },
  });
  expect(screen.queryByRole('option', { name: '住院编号' })).not.toBeInTheDocument();
  expect(screen.getByRole('checkbox', { name: '住院信息 / 住院号' })).toBeChecked();
  const fieldSearch = screen.getByLabelText('搜索字段或分类');
  fireEvent.change(fieldSearch, { target: { value: '姓名' } });
  fireEvent.click(await screen.findByRole('checkbox', { name: '患者基本信息 / 姓名' }));
  expect(screen.getByText('已选 2 个字段')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '另存为常用组合' }));
  fireEvent.change(screen.getByLabelText('常用组合名称'), { target: { value: '患者编号' } });
  fireEvent.click(screen.getByRole('button', { name: '保存组合' }));
  expect(await screen.findByText('已保存「患者编号」')).toBeInTheDocument();
  expect(save).toHaveBeenCalledWith('/api/export-settings/presets', {
    name: '患者编号', fieldCodes: ['col_002', 'col_013'],
  }, 'test');
  fireEvent.click(screen.getByRole('button', { name: '应用设置' }));
  fireEvent.click(screen.getByRole('button', { name: '导出 Excel' }));
  expect(onExport).toHaveBeenLastCalledWith(expect.objectContaining({ fieldCodes: ['col_002', 'col_013'] }));

  const settingsButton = screen.getByRole('button', { name: '导出设置' });
  await waitFor(() => expect(settingsButton).toBeEnabled());
  fireEvent.click(settingsButton);
  fireEvent.click(screen.getByRole('radio', { name: /完整模板/ }));
  expect(await screen.findByRole('group', { name: '可导出字段' })).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: '应用设置' }));
  fireEvent.click(screen.getByRole('button', { name: '导出 Excel' }));
  expect(onExport.mock.lastCall?.[0]).not.toHaveProperty('fieldCodes');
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
