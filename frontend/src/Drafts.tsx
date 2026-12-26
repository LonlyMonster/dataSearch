import { Button, Modal, TextInput } from '@carbon/react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, post, request, type Session } from './api';
import { Records, type FieldInfo, type Row, type Search } from './Records';
import { RecordFields, RecordInput, type Field } from './RecordDetail';
import { SystemNotification } from './SystemNotification';

type Common = { session: Session; onExpired: (error: unknown) => void };
type Check = { message?: string; draftId?: number };

export function DraftList({ session, fields, onExpired, open }: Common & {
  fields: FieldInfo[]; open: (id: number) => void;
}) {
  const csrf = session.csrfToken;
  const [creating, setCreating] = useState(false);
  const [target, setTarget] = useState<Row>();
  const [number, setNumber] = useState('');
  const [check, setCheck] = useState<Check>({});
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const sequence = useRef(0);
  const search = useCallback(async (query: Search) => {
    try {
      return await (await post('/api/drafts/search', query, csrf)).json();
    } catch (error) { onExpired(error); throw error; }
  }, [csrf, onExpired]);

  function close() {
    sequence.current++;
    setCreating(false);
    setNumber('');
    setTarget(undefined);
    setCheck({});
  }

  async function lookup() {
    if (!number.trim()) return;
    const current = ++sequence.current;
    try {
      const result = await (await post('/api/drafts/check', { hospitalNo: number }, csrf)).json();
      if (current === sequence.current) setCheck(result);
    } catch (error) {
      onExpired(error);
      if (current === sequence.current) setCheck({ message: (error as Error).message });
    }
  }

  async function confirm() {
    if (busy) return;
    if (check.draftId) return open(check.draftId);
    setBusy(true);
    sequence.current++;
    try {
      if (target) {
        await post(`/api/drafts/${target.id}?version=${target.version}`, {}, csrf, 'DELETE');
        setRevision((v) => v + 1);
        close();
      } else {
        const result = await (await post('/api/drafts', { hospitalNo: number }, csrf)).json();
        open(result.id);
      }
    } catch (error) {
      onExpired(error);
      setCheck({ message: (error as Error).message });
      if (!target && error instanceof ApiError && error.status === 409) await lookup();
    } finally { setBusy(false); }
  }

  return <>
    <Records drafts admin={session.role === 'admin'} search={search} fields={fields} csrf={csrf}
      onExpired={onExpired} revision={revision} onNew={() => setCreating(true)}
      onDelete={setTarget} onOpenRecord={open} />
    {(creating || target) && <Modal open className="filter-modal" size="sm" danger={!!target}
      modalHeading={target ? '删除草稿' : '新建草稿'}
      primaryButtonText={target ? '确认删除' : check.draftId ? '继续录入' : '创建并录入'}
      secondaryButtonText="取消" primaryButtonDisabled={busy || (creating && !number.trim())}
      selectorPrimaryFocus={target ? '.cds--btn--secondary' : '#new-number'}
      onRequestClose={() => { if (!busy) close(); }} onRequestSubmit={() => void confirm()}>
      {target ? <p>确认删除住院号 {target.values.col_013}（{target.values.col_002 || '未填写姓名'}）的全部草稿内容？删除后无法恢复。</p>
        : <TextInput id="new-number" labelText="住院号（必填）" value={number} disabled={busy}
          invalid={!!check.message && !check.draftId}
          invalidText={<span role="alert">{check.message}</span>}
          helperText={check.draftId ? <span role="status">{check.message}，可继续录入。</span> : undefined}
          onBlur={() => void lookup()} onChange={(event) => {
            sequence.current++;
            setNumber(event.target.value);
            setCheck({});
          }} />}
      {target && check.message && <p role="alert">{check.message}</p>}
    </Modal>}
  </>;
}

type Group = { code: string; name: string; items: Field[] };
type Draft = {
  values: Record<string, string>; errors: Record<string, string>; revisions: Record<string, number>;
  version: number; updated: string; editor: string; groups: Group[];
};

export function DraftEditor({ session, id, onExpired, back, submitted, onDirty }: Common & {
  id: number; back: () => void; submitted: (number: string) => void; onDirty: (dirty: boolean) => void;
}) {
  const base = '/api/drafts/' + id;
  const csrf = session.csrfToken;
  const [data, setData] = useState<Draft>();
  const [selected, setSelected] = useState('');
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [revision, setRevision] = useState(0);
  const [conflict, setConflict] = useState(false);
  const [success, setSuccess] = useState('');
  const checkId = useRef(0);
  const dirty = Object.keys(edits).length > 0;
  const current = data?.groups.find((group) => group.code === selected);

  useEffect(() => { onDirty(dirty || busy); return () => onDirty(false); }, [dirty, busy, onDirty]);
  useEffect(() => {
    const abort = new AbortController();
    request(base, { signal: abort.signal }).then((response) => response.json()).then((draft: Draft) => {
      if (abort.signal.aborted) return;
      setData(draft);
      setSelected((previous) => previous || draft.groups[0].code);
      setErrors(draft.errors);
      setConflict(false);
      setMessage('');
      setEdits({});
    }).catch((error) => {
      if (!abort.signal.aborted) { onExpired(error); setMessage(error.message); }
    });
    return () => abort.abort();
  }, [base, revision, onExpired]);

  async function checkNumber(value: string) {
    const ticket = ++checkId.current;
    try {
      const result: Check = await (await post('/api/drafts/check', { hospitalNo: value, draftId: id }, csrf)).json();
      if (ticket === checkId.current && result.message) {
        setErrors((previous) => ({ ...previous, col_013: result.message! }));
      }
    } catch (error) { onExpired(error); setMessage((error as Error).message); }
  }

  async function act(action: 'save' | 'switch' | 'back' | 'submit', next?: string) {
    if (busy) return;
    if (!data) { if (action === 'back') back(); return; }
    if (conflict && action === 'back') {
      if (!dirty || window.confirm('当前大类有冲突，确定放弃未保存的输入并返回吗？')) back();
      return;
    }
    checkId.current++;
    setBusy(true);
    setMessage('');
    setSuccess('');
    try {
      let version = data.version;
      if (dirty) {
        const response = await post(base + '/groups/' + selected, {
          revision: data.revisions[selected] ?? 0, values: edits,
        }, csrf, 'PATCH');
        const saved = await response.json();
        version = saved.version;
        setData({ ...data, ...saved });
        setErrors(saved.errors);
        setEdits({});
        if (action === 'save') setSuccess('当前大类已保存到草稿');
      }
      if (action === 'submit') {
        const result = await (await post(base + '/submit?version=' + version, {}, csrf)).json();
        submitted(result.hospitalNo);
      } else if (action === 'back') back();
      else if (next) setSelected(next);
    } catch (error) {
      onExpired(error);
      setMessage((error as Error).message);
      if (error instanceof ApiError) {
        if (Object.keys(error.fields).length) {
          setErrors((previous) => ({ ...previous, ...error.fields }));
          const first = data.groups.find((g) => g.items.some((field) => error.fields[field.fieldCode]));
          if (first) setSelected(first.code);
        } else if (error.status === 409 || error.status === 404) setConflict(true);
      }
    } finally { setBusy(false); }
  }

  return <section className="record-detail-panel draft-editor">
    <header className="page-head">
      <div>
        <Button className="record-back" kind="ghost" size="sm" disabled={busy} onClick={() => void act('back')}>返回草稿列表</Button>
        <h1>{data?.values.col_002 || '新增住院信息'}</h1>
        {data && <p>住院号 {data.values.col_013} · {busy ? '正在保存…' : dirty ? '当前大类未保存' :
          `${data.editor} 保存于 ${new Date(data.updated).toLocaleString('zh-CN')}`}</p>}
      </div>
      <div className="page-actions">
        {conflict && <Button kind="tertiary" onClick={() => {
          if (!dirty || window.confirm('重新载入会丢弃本页未保存的输入，继续吗？')) setRevision((v) => v + 1);
        }}>重新载入</Button>}
        <Button kind="secondary" disabled={!dirty || busy || conflict} onClick={() => void act('save')}>保存当前大类</Button>
        <Button disabled={!data || busy || conflict} onClick={() => void act('submit')}>最终提交</Button>
      </div>
    </header>
    {message && <p className="draft-error" role="alert">{message}</p>}
    {success && <SystemNotification kind="success" title={success} />}
    {!data && !message && <p role="status">正在读取草稿…</p>}
    {data && current && <div className="record-detail">
      <nav className="record-groups" aria-label="字段分组">
        {data.groups.map((group) => {
          const invalid = group.items.some((field) => errors[field.fieldCode]);
          const filled = group.items.some((field) => data.values[field.fieldCode]);
          return <Button key={group.code} kind="ghost" size="sm" disabled={busy || conflict}
            aria-current={group === current ? 'true' : undefined}
            onClick={() => { if (group !== current) void act('switch', group.code); }}>
            {group.name}<small className={invalid ? 'needs-fix' : ''}>{invalid ? '待修正' :
              group === current && dirty ? '未保存' : filled ? '已填写' : ''}</small>
          </Button>;
        })}
      </nav>
      <div key={selected} className="record-fields">
        <h2>{current.name}</h2>
        <RecordFields items={current.items} errors={errors} renderField={(field) => {
          const code = field.fieldCode;
          const value = edits[code] ?? data.values[code] ?? '';
          return <RecordInput key={code} field={field} value={value} markRequired disabled={busy}
            error={errors[code]} onBlur={() => { if (code === 'col_013' && code in edits) void checkNumber(value); }}
            onChange={(input) => {
              if (code === 'col_013') checkId.current++;
              setEdits((previous) => ({ ...previous, [code]: input }));
              setErrors((previous) => ({ ...previous, [code]: '' }));
              setSuccess('');
            }} />;
        }} />
      </div>
    </div>}
  </section>;
}
