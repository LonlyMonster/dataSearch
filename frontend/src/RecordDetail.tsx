import { SystemNotification } from './SystemNotification';
import { Button, Select, SelectItem, TextInput } from '@carbon/react';
import { useEffect, useState } from 'react';
import { ApiError, post, request } from './api';
import { History } from './History';
import { displayValue, storedValue } from './record-format';

type Group = { code: string; name: string; size: number };
type Detail = { version: number; hospitalNo: string; name: string | null; groups: Group[] };
type Field = {
  fieldCode: string; displayName: string; kind: string; required: boolean;
  value: string | null; format: string | null; options: Record<string, string>; readOnly?: boolean;
};
type Batch = { batchId: number; rowNumber: number; filename: string };
type Original = { fieldCode: string; displayName: string; readOnly?: boolean; original: {
  raw: string | null; kind: string; number_format: string; formula: string | null;
} | null };

export function RecordDetail({ id, csrf, onBack, onSaved, onDirty, onExpired }: {
  id: number; csrf: string; onBack: () => void; onSaved: () => void;
  onDirty: (dirty: boolean) => void; onExpired: (error: unknown) => void;
}) {
  const base = `/api/records/${id}`;
  const [detail, setDetail] = useState<Detail>();
  const [groups, setGroups] = useState<Record<string, Field[]>>({});
  const [selection, setSelection] = useState('');
  const [edits, setEdits] = useState<Record<string, string | null>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState('');
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [revision, setRevision] = useState(0);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [nextBatch, setNextBatch] = useState<number | null>(null);
  const [beforeBatch, setBeforeBatch] = useState<number | null>(null);
  const [batch, setBatch] = useState('');
  const [original, setOriginal] = useState<Original[]>();
  const dirty = Object.keys(edits).length > 0;
  const fields = groups[selection];

  useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);

  useEffect(() => {
    const abort = new AbortController();
    request(base, { signal: abort.signal }).then((r) => r.json()).then((data: Detail) => {
      if (abort.signal.aborted) return;
      setDetail(data);
      setSelection((current) => current || data.groups[0]?.code || '');
    }).catch((error) => {
      if (!abort.signal.aborted) { onExpired(error); setMessage(error.message); }
    });
    return () => abort.abort();
  }, [base, revision, onExpired]);

  useEffect(() => {
    const abort = new AbortController();
    const query = beforeBatch === null ? '' : `?before=${beforeBatch}`;
    request(base + '/originals' + query, { signal: abort.signal }).then((r) => r.json()).then((data) => {
      if (!abort.signal.aborted) {
        setBatches((current) => beforeBatch === null ? data.items : [...current, ...data.items]);
        setNextBatch(data.nextCursor);
      }
    }).catch((error) => {
      if (!abort.signal.aborted) { onExpired(error); setMessage(error.message); }
    });
    return () => abort.abort();
  }, [base, beforeBatch, onExpired]);

  useEffect(() => {
    if (!selection || !detail || fields || conflict || batch) return;
    const abort = new AbortController();
    request(`${base}/groups/${selection}`, { signal: abort.signal }).then((r) => r.json()).then((data) => {
      if (abort.signal.aborted) return;
      if (data.version !== detail.version) {
        setConflict(true);
        setMessage('记录已在其他窗口更新，请重新载入。');
      } else {
        setGroups((previous) => ({ ...previous, [selection]: data.items }));
      }
    }).catch((error) => {
      if (!abort.signal.aborted) { onExpired(error); setMessage(error.message); }
    });
    return () => abort.abort();
  }, [base, selection, detail, fields, conflict, batch, onExpired]);

  useEffect(() => {
    if (!batch || !selection) return;
    const abort = new AbortController();
    request(`${base}/originals/${batch}/${selection}`, { signal: abort.signal }).then((r) => r.json()).then((data) => {
      if (!abort.signal.aborted) setOriginal(data.items);
    }).catch((error) => {
      if (!abort.signal.aborted) { onExpired(error); setMessage(error.message); }
    });
    return () => abort.abort();
  }, [base, batch, selection, onExpired]);

  function edit(field: Field, value: string) {
    const initial = displayValue(field.value, field.format);
    setErrors((previous) => {
      const next = { ...previous };
      delete next[field.fieldCode];
      return next;
    });
    setSuccess('');
    setEdits((previous) => {
      const next = { ...previous };
      if (value === initial) delete next[field.fieldCode];
      else next[field.fieldCode] = value === '' ? null : value;
      return next;
    });
  }

  function reload() {
    if (dirty && !window.confirm('重新载入将丢弃未保存的修改，继续吗？')) return;
    setEdits({}); setErrors({}); setGroups({}); setDetail(undefined);
    setConflict(false); setMessage(''); setSuccess('');
    setRevision((value) => value + 1);
  }

  async function save() {
    if (!detail || !dirty || saving || conflict || batch) return;
    setSaving(true); setMessage(''); setErrors({}); setSuccess('');
    try {
      const allFields = Object.values(groups).flat();
      const values = Object.fromEntries(Object.entries(edits).map(([code, value]) => [
        code, value === null ? null : storedValue(value, allFields.find((field) => field.fieldCode === code)?.format),
      ]));
      const result = await (await post(base, { version: detail.version, values }, csrf, 'PATCH')).json();
      setEdits({}); setGroups({}); setDetail(undefined);
      setSuccess(result.changed ? `已保存 ${result.changed} 项修改。` : '记录内容没有变化。');
      setRevision((value) => value + 1);
      onSaved();
    } catch (error) {
      onExpired(error);
      if (error instanceof ApiError) {
        setErrors(error.fields);
        if (error.status === 409 && !Object.keys(error.fields).length) setConflict(true);
      }
      setMessage(error instanceof Error ? error.message : '保存失败，请重试。');
    } finally {
      setSaving(false);
    }
  }

  return <section className="record-detail-panel" aria-labelledby="record-detail-heading">
    <Button className="record-back" kind="secondary" size="sm" onClick={onBack} disabled={saving}>
      返回住院记录
    </Button>
    <header className="page-head">
      <div>
        <h1 id="record-detail-heading">{detail?.name || '住院记录详情'}</h1>
        {detail && <p>住院号 {detail.hospitalNo} · 版本 {detail.version}</p>}
      </div>
      <div className="page-actions">
        {conflict && <Button kind="tertiary" onClick={reload}>重新载入</Button>}
        <Button onClick={() => void save()} disabled={!dirty || !detail || saving || conflict || !!batch}>
          {saving ? '正在保存' : '保存修改'}
        </Button>
      </div>
    </header>
    {message && <SystemNotification kind="error" title={message} />}
    {success && <SystemNotification kind="success" title={success} />}
    {!detail && !message && <p role="status">正在载入住院记录…</p>}
    {detail && <div className="record-detail">
      <nav className="record-groups" aria-label="字段分组">
        {detail.groups.map((group) => <Button key={group.code} kind="ghost" size="sm"
          aria-current={group.code === selection ? 'true' : undefined}
          onClick={() => { if (selection !== group.code) { setOriginal(undefined); setSelection(group.code); } }}>
          {group.name}{groups[group.code]?.some((field) => errors[field.fieldCode]) && ' · 有待修正'}
        </Button>)}
      </nav>
      <div key={selection} className="record-fields" role="region" aria-labelledby="record-fields-heading" tabIndex={0}>
        <h2 id="record-fields-heading">{detail.groups.find((group) => group.code === selection)?.name}</h2>
        {batches.length > 0 && <div className="original-selector">
          <Select id="original-batch" labelText="数据版本" value={batch}
            onChange={(event) => { setOriginal(undefined); setBatch(event.target.value); }}>
            <SelectItem value="" text="当前值（可编辑）" />
            {batches.map((item) => <SelectItem key={item.batchId} value={item.batchId}
              text={`导入原值 · 批次 ${item.batchId} · ${item.filename} 第 ${item.rowNumber} 行`} />)}
          </Select>
          {nextBatch !== null && <Button kind="ghost" size="sm" onClick={() => setBeforeBatch(nextBatch)}>更多批次</Button>}
        </div>}
        {batch ? <dl className="original-values">
          {!original && <div role="status">正在载入导入原值…</div>}
          {original?.map(({ fieldCode, displayName, readOnly, original: cell }) => <div key={fieldCode}>
            <dt>{displayName}</dt><dd>{readOnly ? '' : cell?.raw ?? '空白'}</dd>
            {cell && cell.number_format !== 'General' && <dd className="field-metadata">Excel 格式 {cell.number_format}</dd>}
          </div>)}
        </dl> : <div className="editable-values">
          {!fields && !conflict && <p role="status">正在载入字段…</p>}
          {fields?.map((field) => {
            const value = field.fieldCode in edits ? edits[field.fieldCode] ?? '' : displayValue(field.value, field.format);
            const properties = {
              id: field.fieldCode, labelText: field.fieldCode === 'col_005' ? '手术种类' : field.displayName, value,
              required: field.required, disabled: saving || conflict,
              invalid: Boolean(errors[field.fieldCode]), invalidText: errors[field.fieldCode],
              onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => edit(field, event.target.value),
            };
            return field.kind === 'enum' ? <Select key={field.fieldCode} {...properties}>
              <SelectItem value="" text="请选择" />
              {Object.entries(field.options).map(([code, label]) => <SelectItem key={code} value={code} text={label} />)}
            </Select> : <TextInput key={field.fieldCode} {...properties} readOnly={field.readOnly}
              type={field.kind === 'date' ? 'date' : 'text'}
              helperText={field.format?.endsWith('%') ? '单位 %' : undefined} />;
          })}
        </div>}
      </div>
      <History key={revision} record={id} revision={revision} onExpired={onExpired} />
    </div>}
  </section>;
}
