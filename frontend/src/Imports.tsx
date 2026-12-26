import { SystemNotification } from './SystemNotification';
import { Button, Checkbox, FileUploader } from '@carbon/react';
import { useEffect, useRef, useState } from 'react';
import { downloadResponse, post, request } from './api';

type Job = {
  preflightId: string; filename: string;
  status: 'queued' | 'running' | 'ready' | 'blocked' | 'committing' | 'committed' | 'failed';
  totalRows: number; created: number; updated: number; unchanged: number;
  warnings: number; errors: number; message?: string; batchId?: number;
  issuePreview?: { row: number; column: string; reason: string; fieldName: string }[];
};

const labels = {
  queued: '等待校验', running: '正在校验', ready: '校验完成', blocked: '校验未通过',
  committing: '正在提交', committed: '导入成功', failed: '处理失败',
};
const running = (job: Job) => ['queued', 'running', 'committing'].includes(job.status);
const operationLabels = {
  change: '正在处理…',
  upload: '正在上传…',
  download: '正在准备下载…',
};

export function Imports({ csrf, onCommitted, onBack, onExpired }: {
  csrf: string; onCommitted: () => void; onBack: () => void; onExpired: (error: unknown) => void;
}) {
  const [job, setJob] = useState<Job>();
  const [operation, setOperation] = useState<keyof typeof operationLabels | null>(null);
  const [error, setError] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [pickerVersion, setPickerVersion] = useState(0);
  const reportedBatch = useRef<number | undefined>(undefined);
  const busy = operation !== null;
  const jobPath = job && `/api/imports/${job.preflightId}`;
  const shouldPoll = job && running(job);
  const headers = { 'X-CSRF-Token': csrf };

  useEffect(() => {
    if (!jobPath || !shouldPoll) return;
    const controller = new AbortController();
    let timer: number;
    const tick = async () => {
      try {
        const next = await (await request(jobPath, { signal: controller.signal })).json() as Job;
        if (controller.signal.aborted) return;
        setJob(next);
        setError('');
        if (running(next)) timer = window.setTimeout(tick, 350);
        if (next.status === 'committed' && next.batchId !== reportedBatch.current) {
          reportedBatch.current = next.batchId;
          onCommitted();
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        onExpired(err);
        setError(err instanceof Error ? err.message : '无法查询导入状态。');
        timer = window.setTimeout(tick, 1500);
      }
    };
    timer = window.setTimeout(tick, 250);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [jobPath, shouldPoll, onCommitted, onExpired]);

  async function perform(action: () => Promise<void>, kind: keyof typeof operationLabels = 'change') {
    setOperation(kind);
    setError('');
    try {
      await action();
    } catch (err) {
      onExpired(err);
      setError(err instanceof Error ? err.message : '操作未完成，请重试。');
    } finally {
      setOperation(null);
    }
  }

  async function upload(file: File) {
    await perform(async () => {
      const data = new FormData();
      data.append('file', file);
      setConfirmed(false);
      const response = await request('/api/imports/preflight', { method: 'POST', headers, body: data });
      setJob(await response.json());
    }, 'upload');
    setPickerVersion((version) => version + 1);
  }

  async function commit() {
    if (!jobPath) return;
    await perform(async () => {
      const next = await (await post(`${jobPath}/commit`, { warningsConfirmed: confirmed }, csrf)).json() as Job;
      setJob(next);
      if (next.status === 'committed' && next.batchId !== reportedBatch.current) {
        reportedBatch.current = next.batchId;
        onCommitted();
      }
    });
  }

  function download(path: string, filename: string) {
    return perform(async () => downloadResponse(await request(path), filename), 'download');
  }

  return <section aria-labelledby="imports-heading">
    <header className="page-head">
      <div><h1 id="imports-heading">导入 Excel</h1><p>使用 630 列模板的 Sheet1，每批最多 10,000 行</p></div>
      <Button kind="secondary" size="md" disabled={busy}
        onClick={() => void download('/api/imports/template.xlsx', '项目.xlsx')}>下载导入模板</Button>
    </header>
    {error && <SystemNotification kind="error" title={error} />}
    <div className="import-panel">
      {!job && <FileUploader key={pickerVersion} labelTitle="选择 Excel 工作簿" labelDescription="支持 .xlsx 文件"
        buttonLabel="选择文件" filenameStatus="edit" accept={['.xlsx']} disabled={busy}
        onChange={(event) => {
          if (event.target instanceof HTMLInputElement && event.target.files?.[0]) {
            void upload(event.target.files[0]);
          }
        }} />}
      {operation && operation !== 'download' && <p role="status">{operationLabels[operation]}</p>}
      <span className="cds--visually-hidden" role="status">
        {operation === 'download' ? operationLabels.download : ''}
      </span>
      {job && <>
        <h2>{job.filename}</h2>
        <p role="status">{labels[job.status]}</p>
        {job.message && <SystemNotification kind="error" title={job.message} />}
        {!running(job) && <dl className="import-summary">
          {[['数据行', job.totalRows], ['新增', job.created], ['更新', job.updated],
            ['无变化', job.unchanged], ['警告', job.warnings], ['需修正的问题', job.errors]].map(([label, count]) =>
            <div key={label}><dt>{label}</dt><dd>{count}</dd></div>)}
        </dl>}
        {job.status === 'blocked' && <div className="import-problem" role="alert">
          <strong>这份文件暂时无法导入，系统未写入任何记录。</strong>
          {!!job.issuePreview?.length && <ul>{job.issuePreview.map((issue, index) => <li key={index}>
            {issue.row > 0 ? `第 ${issue.row} 行${issue.column ? ` · ${issue.column} 列` : ''} · ` : ''}
            {issue.reason === '缺少工作表 Sheet1'
              ? '文件里没有名为 Sheet1 的工作表。请下载导入模板，将数据填入模板中的 Sheet1。'
              : issue.reason}
          </li>)}</ul>}
          <p>{job.errors > (job.issuePreview?.length ?? 0) ? '下载问题清单查看全部原因。' : ''}修正后请重新上传。</p>
        </div>}
        {job.status === 'ready' && job.warnings > 0 && <Checkbox id="confirm-import-warnings"
          labelText="我已核对校验警告" checked={confirmed}
          onChange={(_, data) => setConfirmed(data.checked)} />}
        <div className="page-actions">
          {(job.status === 'blocked' || job.status === 'ready') && (job.errors > 0 || job.warnings > 0) &&
            <Button kind="secondary" size="md" disabled={busy}
              onClick={() => void download(`${jobPath}/errors.xlsx`, '导入问题清单.xlsx')}>下载问题清单</Button>}
          {job.status === 'ready' && <Button size="md" disabled={busy || (job.warnings > 0 && !confirmed)}
            onClick={() => void commit()}>确认导入</Button>}
          {job.status === 'committed' && <Button size="md" disabled={busy} onClick={onBack}>返回住院记录</Button>}
          {!running(job) && <Button kind={['ready', 'committed'].includes(job.status) ? 'secondary' : 'primary'} size="md" disabled={busy} onClick={() => void perform(async () => {
            await request(jobPath!, { method: 'DELETE', headers });
            setJob(undefined);
          })}>导入其他文件</Button>}
        </div>
      </>}
    </div>
  </section>;
}
