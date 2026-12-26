import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { FieldMapping } from '../src/FieldMapping';
import * as api from '../src/api';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test('shows the original mapping and searches both a primary field and its alias', async () => {
  const request = vi.spyOn(api, 'request').mockResolvedValue(Response.json({ items: [
    { column: 'M', header: 'A1.住院号', fieldCode: 'col_013', displayName: 'A1.住院号', aliasOf: null, ignored: false },
    { column: 'WA', header: '住院号', fieldCode: 'col_1101', displayName: 'A1.住院号', aliasOf: 'col_013', ignored: false },
    { column: 'G', header: '身份证号', fieldCode: 'col_007', displayName: '身份证号', aliasOf: null, ignored: true },
    { column: 'C', header: '模板表头', fieldCode: 'col_003', displayName: '网页子项', aliasOf: null, ignored: false },
  ] }));
  render(<FieldMapping onExpired={vi.fn()} />);
  expect(await screen.findByText('跳过导入')).toBeInTheDocument();
  const search = screen.getByLabelText('搜索模板列、原始表头、字段编号或网页显示名称');
  fireEvent.change(search, { target: { value: 'col_013' } });
  expect(screen.getByText('A1.住院号')).toBeInTheDocument();
  expect(screen.getByText('A1.住院号')).toHaveAttribute('title', 'A1.住院号');
  expect(screen.getAllByRole('columnheader')[3]).toHaveTextContent('网页显示名称');
  const row = screen.getByText('A1.住院号').closest('tr')!;
  expect(within(row).getAllByRole('cell')[3]).toHaveTextContent(/^住院号$/);
  expect(screen.getByText('别名列，校验 col_013')).toBeInTheDocument();
  expect(screen.getByText('别名列，校验 col_013')).toHaveAttribute('title', '别名列，校验 col_013');
  expect(screen.queryByText('身份证号')).not.toBeInTheDocument();
  fireEvent.change(search, { target: { value: '网页子项' } });
  expect(screen.getByText('模板表头')).toBeInTheDocument();
  expect(screen.queryByText('A1.住院号')).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledOnce();
});
