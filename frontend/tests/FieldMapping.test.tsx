import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { FieldMapping } from '../src/FieldMapping';
import * as api from '../src/api';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test('shows the original mapping and searches both a primary field and its alias', async () => {
  const request = vi.spyOn(api, 'request').mockResolvedValue(Response.json({ items: [
    { column: 'M', header: 'A1.住院号', fieldCode: 'col_013', aliasOf: null, ignored: false },
    { column: 'WA', header: '住院号', fieldCode: 'col_1101', aliasOf: 'col_013', ignored: false },
    { column: 'G', header: '身份证号', fieldCode: 'col_007', aliasOf: null, ignored: true },
  ] }));
  render(<FieldMapping onExpired={vi.fn()} />);
  expect(await screen.findByText('跳过导入')).toBeInTheDocument();
  const search = screen.getByLabelText('搜索模板列、原始表头或字段编号');
  fireEvent.change(search, { target: { value: 'col_013' } });
  expect(screen.getByText('A1.住院号')).toBeInTheDocument();
  expect(screen.getByText('A1.住院号')).toHaveAttribute('title', 'A1.住院号');
  expect(screen.getByText('别名列，校验 col_013')).toBeInTheDocument();
  expect(screen.getByText('别名列，校验 col_013')).toHaveAttribute('title', '别名列，校验 col_013');
  expect(screen.queryByText('身份证号')).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledOnce();
});
