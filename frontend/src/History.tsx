import { SystemNotification } from './SystemNotification';
import { Button, Select, SelectItem, TextInput } from '@carbon/react';
import { useEffect, useState } from 'react';
import { request } from './api';
import { historyValue } from './record-format';

type Event = {
  actor?: string; id: number; recordId: number; hospitalNo: string; fieldName: string;
  oldValue: string | null; newValue: string | null; oldFormat: string | null; newFormat: string | null;
  source: 'manual' | 'import'; batchId: number | null; changedAt: string; importFilename: string | null;
};
type Result = { items: Event[]; nextCursor: number | null };

function changedAt(value: string) {
  return new Date(value.replace(' ', 'T') + 'Z').toLocaleString('zh-CN', { hour12: false });
}

export function History({ record, revision, onExpired }: {
  record?: number; revision: number; onExpired: (error: unknown) => void;
}) {
  const [draft, setDraft] = useState({ hospital: '', source: '', actor: '' });
  const [query, setQuery] = useState(draft);
  const [result, setResult] = useState<Result>({ items: [], nextCursor: null });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [cursor, setCursor] = useState<number | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    const parameters = new URLSearchParams({ limit: record ? '20' : '50' });
    if (!record && query.hospital.trim()) parameters.set('hospitalNo', query.hospital.trim());
    if (!record && query.actor.trim()) parameters.set('actor', query.actor.trim());
    if (!record && query.source) parameters.set('source', query.source);
    if (cursor !== null) parameters.set('cursor', String(cursor));
    setError('');
    setLoading(true);
    request(`${record ? `/api/records/${record}/history` : '/api/history'}?${parameters}`, { signal: abort.signal })
      .then((response) => response.json()).then((data: Result) => {
        if (!abort.signal.aborted) setResult((previous) => cursor === null ? data : {
          items: [...previous.items, ...data.items], nextCursor: data.nextCursor,
        });
      }).catch((err) => {
        if (!abort.signal.aborted) { onExpired(err); setError(err.message); }
      }).finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [record, query, cursor, revision, onExpired]);
  return <section className={record ? 'detail-history' : 'history-page'} tabIndex={record ? 0 : undefined}
    aria-label={record ? '本条记录的修改历史' : '修改历史'}>
    {record ? <h2>最近修改</h2> : <>
      <header className="page-head"><h1>修改历史</h1></header>
      <form className="history-filters" onSubmit={(event) => { event.preventDefault(); setCursor(null); setQuery({ ...draft }); }}>
        <TextInput id="history-hospital" labelText="住院号" value={draft.hospital}
          onChange={(event) => setDraft({ ...draft, hospital: event.target.value })} />
        <TextInput id="history-actor" labelText="操作人" value={draft.actor}
          onChange={(event) => setDraft({ ...draft, actor: event.target.value })} />
        <Select id="history-source" labelText="来源" value={draft.source}
          onChange={(event) => setDraft({ ...draft, source: event.target.value })}>
          <SelectItem value="" text="全部来源" /><SelectItem value="manual" text="人工编辑" />
          <SelectItem value="import" text="Excel 导入" />
        </Select>
        <Button type="submit" size="md">查询</Button>
      </form>
    </>}
    {error && <SystemNotification kind="error" title={error} />}
    {loading && <p className="history-loading" role="status">正在查询修改历史…</p>}
    {!loading && !error && result.items.length === 0 && <p className="history-empty">没有符合条件的修改记录。</p>}
    {record ? <ol className="history-events">
      {result.items.map((item) => <li key={item.id}>
        <strong>{item.fieldName}</strong>
        <p>{historyValue(item.oldValue, item.oldFormat)} → {historyValue(item.newValue, item.newFormat)}</p>
        <small>{item.source === 'manual' ? '人工编辑' : `Excel 导入 · 批次 ${item.batchId}`} · {item.actor || '—'} · {changedAt(item.changedAt)}</small>
        {item.source === 'import' && item.importFilename && <small className="history-import-file">
          导入文件 {item.importFilename}
        </small>}
      </li>)}
    </ol> : result.items.length > 0 && <div className="table-scroll">
      <table className="cds--data-table"><thead><tr>
        {['住院号', '字段', '旧值', '新值', '来源', '批次', '导入文件', '操作人', '修改时间'].map((label) => <th key={label} scope="col">{label}</th>)}
      </tr></thead><tbody>
        {result.items.map((item) => <tr key={item.id}>
          <td>{item.hospitalNo}</td><td>{item.fieldName}</td>
          <td>{historyValue(item.oldValue, item.oldFormat)}</td><td>{historyValue(item.newValue, item.newFormat)}</td>
          <td>{item.source === 'manual' ? '人工编辑' : 'Excel 导入'}</td><td>{item.batchId ?? '—'}</td>
          <td>{item.importFilename ?? '–'}</td>
          <td>{item.actor || '—'}</td>
          <td>{changedAt(item.changedAt)}</td>
        </tr>)}
      </tbody></table>
    </div>}
    {result.nextCursor !== null && <Button kind="ghost" size="sm" disabled={loading}
      onClick={() => setCursor(result.nextCursor)}>更多修改记录</Button>}
  </section>;
}
