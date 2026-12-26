import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { Imports } from '../src/Imports';
import * as api from '../src/api';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test('uploads a workbook and requires warning confirmation before submitting', async () => {
  const job = {
    preflightId: 'test', filename: 'case.xlsx', status: 'ready', totalRows: 1,
    created: 1, updated: 0, unchanged: 0, warnings: 1, errors: 0,
  };
  const request = vi.spyOn(api, 'request').mockResolvedValue(Response.json(job));
  const post = vi.spyOn(api, 'post').mockResolvedValue(Response.json({ ...job, status: 'committed', batchId: 3 }));
  const onCommitted = vi.fn();
  const onBack = vi.fn();
  const { container } = render(<Imports csrf="token" onCommitted={onCommitted} onBack={onBack} onExpired={vi.fn()} />);
  fireEvent.change(container.querySelector('input[type=file]')!, {
    target: { files: [new File(['test'], 'case.xlsx')] },
  });
  const commit = await screen.findByRole('button', { name: '确认导入' });
  expect(request).toHaveBeenCalledWith('/api/imports/preflight', expect.objectContaining({ method: 'POST' }));
  expect(commit).toBeDisabled();
  expect(screen.getByRole('button', { name: '下载问题清单' })).toHaveClass('cds--btn--secondary');
  fireEvent.click(screen.getByRole('checkbox', { name: '我已核对校验警告' }));
  expect(commit).toBeEnabled();
  fireEvent.click(commit);
  await waitFor(() => expect(onCommitted).toHaveBeenCalledOnce());
  expect(post).toHaveBeenCalledWith('/api/imports/test/commit', { warningsConfirmed: true }, 'token');
  expect(screen.getByRole('button', { name: '导入其他文件' })).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: '返回住院记录' }));
  expect(onBack).toHaveBeenCalledOnce();
});

test('explains the missing worksheet before asking the user to try again', async () => {
  vi.spyOn(api, 'request').mockResolvedValue(Response.json({
    preflightId: 'test', filename: 'notes.xlsx', status: 'blocked', totalRows: 0, created: 0,
    updated: 0, unchanged: 0, warnings: 0, errors: 1,
    issuePreview: [{ row: 0, column: '', reason: '缺少工作表 Sheet1', fieldName: '' }],
  }));
  const { container } = render(<Imports csrf="token" onCommitted={vi.fn()} onBack={vi.fn()} onExpired={vi.fn()} />);
  fireEvent.change(container.querySelector('input[type=file]')!, {
    target: { files: [new File(['test'], 'notes.xlsx')] },
  });
  const message = await screen.findByRole('alert');
  expect(message).toHaveTextContent('文件里没有名为 Sheet1 的工作表');
  expect(message).toHaveTextContent('系统未写入任何记录');
  expect(screen.queryByRole('button', { name: '确认导入' })).not.toBeInTheDocument();
});

test('downloads the template through the same request handling as other import actions', async () => {
  const workbook = new Response('synthetic workbook');
  const request = vi.spyOn(api, 'request').mockResolvedValue(workbook);
  const download = vi.spyOn(api, 'downloadResponse').mockResolvedValue(undefined);
  render(<Imports csrf="token" onCommitted={vi.fn()} onBack={vi.fn()} onExpired={vi.fn()} />);
  const template = screen.getByRole('button', { name: '下载导入模板' });
  expect(template).toHaveClass('cds--btn--secondary');
  fireEvent.click(template);
  expect(request).toHaveBeenCalledWith('/api/imports/template.xlsx');
  await waitFor(() => expect(download).toHaveBeenCalledWith(workbook, '项目.xlsx'));
});

test('keeps the import results and action row in place during a report download', async () => {
  const preflight = Response.json({
    preflightId: 'test', filename: 'notes.xlsx', status: 'blocked', totalRows: 0, created: 0,
    updated: 0, unchanged: 0, warnings: 0, errors: 1,
  });
  const report = new Response('synthetic report');
  let resolveReport!: (response: Response) => void;
  const pendingReport = new Promise<Response>((resolve) => { resolveReport = resolve; });
  const request = vi.spyOn(api, 'request').mockResolvedValueOnce(preflight).mockReturnValueOnce(pendingReport);
  const download = vi.spyOn(api, 'downloadResponse').mockResolvedValue(undefined);
  const { container } = render(<Imports csrf="token" onCommitted={vi.fn()} onBack={vi.fn()} onExpired={vi.fn()} />);
  fireEvent.change(container.querySelector('input[type=file]')!, {
    target: { files: [new File(['test'], 'notes.xlsx')] },
  });
  const button = await screen.findByRole('button', { name: '下载问题清单' });
  const result = screen.getByRole('alert');
  const actionRow = button.parentElement;
  const panel = actionRow?.parentElement;
  const before = Array.from(panel?.children ?? []);

  fireEvent.click(button);
  expect(request).toHaveBeenCalledWith('/api/imports/test/errors.xlsx');
  expect(button).toBeDisabled();
  expect(screen.getByText('正在准备下载…')).toHaveClass('cds--visually-hidden');
  expect(Array.from(panel?.children ?? [])).toEqual(before);
  expect(screen.getByRole('alert')).toBe(result);
  expect(button.parentElement).toBe(actionRow);

  resolveReport(report);
  await waitFor(() => expect(button).toBeEnabled());
  expect(download).toHaveBeenCalledWith(report, '导入问题清单.xlsx');
  expect(Array.from(panel?.children ?? [])).toEqual(before);
});
