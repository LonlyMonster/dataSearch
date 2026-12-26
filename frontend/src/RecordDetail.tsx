import { SystemNotification } from './SystemNotification';
import { Button, Select, SelectItem, TextInput } from '@carbon/react';
import { useEffect, useState, type ReactNode } from 'react';
import { ApiError, post, request } from './api';
import { History } from './History';
import { displayValue, recordFieldLabel, storedValue } from './record-format';

type Group = { code: string; name: string; size: number };
type Detail = { creator?: string; createdAt?: string; version: number; hospitalNo: string; name: string | null; groups: Group[] };
export type Field = {
  fieldCode: string; displayName: string; subgroup?: string | null; readOnly?: boolean;
  kind: string; required: boolean;
  value: string | null; format: string | null; options: Record<string, string>;
};
export function RecordInput({ field, value, error, disabled, onChange, onBlur, markRequired }: {
  field: Field; value: string; error?: string; disabled: boolean; markRequired?: boolean;
  onChange: (value: string) => void; onBlur?: () => void;
}) {
  const properties = {
    id: field.fieldCode, value, disabled, required: field.required,
    labelText: recordFieldLabel(field.displayName) + (markRequired && field.required ? '（必填）' : ''),
    invalid: Boolean(error), invalidText: error, onBlur,
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => onChange(event.target.value),
  };
  return field.kind === 'enum' ? <Select {...properties} disabled={disabled || field.readOnly}>
    <SelectItem value="" text="请选择" />
    {Object.entries(field.options).map(([code, label]) => <SelectItem key={code} value={code} text={label} />)}
  </Select> : <TextInput {...properties} readOnly={field.readOnly}
    type={field.kind === 'date' ? 'date' : 'text'} helperText={field.format?.endsWith('%') ? '单位 %' : undefined} />;
}

export function RecordFields({ items, renderField, errors }: {
  items: Field[];
  renderField: (field: Field) => ReactNode;
  errors: Record<string, string>;
}) {
  const sections = new Map<string | null, Field[]>();
  for (const field of items) {
    const title = field.subgroup ?? null;
    const section = sections.get(title);
    if (section) section.push(field);
    else sections.set(title, [field]);
  }
  return <div className="record-field-sections">
    {[...sections].map(([title, fields]) => {
      const values = <div className="editable-values">
        {fields.map(renderField)}
      </div>;
      if (title === null) return <div key="direct">{values}</div>;
      const invalid = fields.some((field) => errors[field.fieldCode]);
      return <details className="record-subgroup" key={title} open>
        <summary><span>{title}</span><span className="record-subgroup-count">
          {fields.length} 项{invalid && ' · 有待修正'}
        </span></summary>
        {values}
      </details>;
    })}
  </div>;
}

export function RecordDetail({ id, csrf, readOnly = false, onBack, onSaved, onDirty, onExpired }: {
  readOnly?: boolean;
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
    if (!selection || !detail || fields || conflict) return;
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
  }, [base, selection, detail, fields, conflict, onExpired]);

  function edit(field: Field, value: string) {
    if (readOnly || field.readOnly) return;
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
    if (readOnly || !detail || !dirty || saving || conflict) return;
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
    <header className="page-head">
      <div>
        <Button className="record-back" kind="ghost" size="sm" onClick={onBack} disabled={saving}>
          返回住院记录
        </Button>
        <h1 id="record-detail-heading">{detail?.name || '住院记录详情'}</h1>
        {detail && <p>住院号 {detail.hospitalNo}{detail.creator && <span> · 创建人 {detail.creator} · {new Date(detail.createdAt + 'Z').toLocaleString('zh-CN')}</span>}</p>}
      </div>
      <div className="page-actions">
        {conflict && <Button kind="tertiary" onClick={reload}>重新载入</Button>}
        {!readOnly && <Button onClick={() => void save()} disabled={!dirty || !detail || saving || conflict}>
          {saving ? '正在保存' : '保存修改'}
        </Button>}
      </div>
    </header>
    {message && <SystemNotification kind="error" title={message} />}
    {success && <SystemNotification kind="success" title={success} />}
    {!detail && !message && <p role="status">正在载入住院记录…</p>}
    {detail && <div className={readOnly ? 'record-detail record-detail--readonly' : 'record-detail'}>
      <nav className="record-groups" aria-label="字段分组">
        {detail.groups.map((group) => <Button key={group.code} kind="ghost" size="sm"
          aria-current={group.code === selection ? 'true' : undefined}
          onClick={() => setSelection(group.code)}>
          {group.name}{groups[group.code]?.some((field) => errors[field.fieldCode]) && ' · 有待修正'}
        </Button>)}
      </nav>
      <div key={selection} className="record-fields" role="region" aria-labelledby="record-fields-heading" tabIndex={0}>
        <h2 id="record-fields-heading">{detail.groups.find((group) => group.code === selection)?.name}</h2>
        {fields ? <RecordFields items={fields} errors={errors} renderField={(field) => {
            const value = field.fieldCode in edits ? edits[field.fieldCode] ?? '' : displayValue(field.value, field.format);
            return <RecordInput key={field.fieldCode} field={readOnly ? { ...field, readOnly: true } : field} value={value}
              error={errors[field.fieldCode]} disabled={saving || conflict} onChange={(input) => edit(field, input)} />;
          }} /> : !conflict && <p role="status">正在载入字段…</p>}
      </div>
      {!readOnly && <History key={revision} record={id} revision={revision} onExpired={onExpired} />}
    </div>}
  </section>;
}
