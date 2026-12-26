import { SystemNotification } from './SystemNotification';
import '@carbon/styles/css/styles.css';
import './styles.css';
import { Button, Modal } from '@carbon/react';
import { UserAvatar } from '@carbon/react/icons';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ApiError, downloadResponse, post, request, type Session } from './api';
import { Login } from './Login';
import { ChangePassword } from './ChangePassword';
import { Imports } from './Imports';
import { History } from './History';
import { FieldMapping } from './FieldMapping';
import { RecordDetail } from './RecordDetail';
import { DraftList, DraftEditor } from './Drafts';
import { Users } from './Users';
import { Records, type ExportQuery, type Search } from './Records';

function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [checking, setChecking] = useState(true);
  const [connectionError, setConnectionError] = useState('');
  const [page, setPage] = useState('records');
  const [recordId, setRecordId] = useState<number | null>(null);
  const [draftId, setDraftId] = useState<number | null>(null);
  const [created, setCreated] = useState<string>();
  const admin = session?.role === 'admin';
  const dirtyRecord = useRef(false);
  const [help, setHelp] = useState(false);
  const [changingPassword, setChangingPassword] = useState(false);
  const [passwordChanged, setPasswordChanged] = useState(false);
  const [fields, setFields] = useState([]);
  const [recordsRevision, setRecordsRevision] = useState(0);
  const expiry = useRef(0);
  const csrf = session?.csrfToken;

  const applySession = useCallback((data: Session, started: number) => {
    expiry.current = started + data.remainingMs;
    setSession(data);
    setConnectionError('');
    setPasswordChanged(false);
  }, []);
  const expire = useCallback(() => {
    setSession(null);
    setFields([]);
    setDraftId(null);
    setCreated(undefined);
    setPage('records');
    setRecordId(null);
    setHelp(false);
    setChangingPassword(false);
  }, []);
  const readSession = useCallback(async () => {
    const started = Date.now();
    const data = await (await request('/api/session')).json();
    if (!(started + data.remainingMs > Date.now())) return expire();
    applySession(data, started);
  }, [applySession, expire]);

  useEffect(() => {
    readSession().catch((error) => {
      if (!(error instanceof ApiError && error.status === 401)) {
        setConnectionError('无法连接服务器，请重试。');
      }
    }).finally(() => setChecking(false));
  }, [readSession]);

  useLayoutEffect(() => {
    if (!csrf || session?.mustChange) return;
    let disposed = false;
    let liveRequest = false;
    let lastActivity = 0;
    let timer: number;
    let locked = false;
    let lockTimeout: number | undefined;

    function unlock() {
      if (!locked) return;
      locked = false;
      window.clearTimeout(lockTimeout);
      lockTimeout = undefined;
      document.body.hidden = false;
    }
    function checkExpiry() {
      window.clearTimeout(timer);
      const remaining = expiry.current - Date.now();
      if (remaining > 0) {
        timer = window.setTimeout(checkExpiry, remaining);
        return;
      }
      // Cover portals as well as the app, without discarding unsaved edits.
      locked = true;
      document.body.hidden = true;
      if (document.hidden || lockTimeout !== undefined) return;
      lockTimeout = window.setTimeout(expire, 10_000);
      void sync(false);
    }
    const handleError = (error: unknown) => {
      if (disposed) return;
      if (error instanceof ApiError && error.status === 401) expire();
      else setConnectionError('服务器连接异常。');
    };
    async function sync(active: boolean) {
      if (liveRequest || disposed) return;
      liveRequest = true;
      const started = Date.now();
      try {
        const response = active ? await post('/api/session/activity', {}, csrf)
          : await request('/api/session');
        const data = await response.json();
        if (disposed) return;
        if (data.csrfToken !== csrf || !(started + data.remainingMs > Date.now())) {
          expire();
          return;
        }
        applySession(data, started);
        unlock();
        checkExpiry();
      } catch (error) {
        handleError(error);
        if (Date.now() >= expiry.current && !disposed) expire();
      } finally {
        liveRequest = false;
      }
    }
    function markActivity(event: Event) {
      if (locked || !event.isTrusted || Date.now() - lastActivity < 10_000) return;
      if (liveRequest) return;
      lastActivity = Date.now();
      void sync(true);
    }
    function onVisibility() {
      if (document.hidden) return;
      if (Date.now() >= expiry.current) checkExpiry();
      else void sync(false);
    }
    checkExpiry();
    const events = ['pointerdown', 'keydown', 'wheel'];
    events.forEach((event) => window.addEventListener(event, markActivity, { passive: true }));
    document.addEventListener('visibilitychange', onVisibility);
    request('/api/fields').then((response) => response.json()).then((data) => {
      if (!disposed) setFields(data.items);
    }).catch(handleError);
    return () => {
      disposed = true;
      window.clearTimeout(timer);
      unlock();
      events.forEach((event) => window.removeEventListener(event, markActivity));
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [csrf, session?.mustChange, applySession, expire]);

  const search = useCallback(async (query: Search) => {
    try {
      return await (await post('/api/records/search', query, csrf)).json();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) expire();
      throw error;
    }
  }, [csrf, expire]);
  const refreshRecords = useCallback(() => setRecordsRevision((value) => value + 1), []);
  const onExpired = useCallback((error: unknown) => {
    if (error instanceof ApiError && error.status === 401) expire();
  }, [expire]);
  const exportRecords = useCallback(async (query: ExportQuery) => {
    try {
      await downloadResponse(await post('/api/exports', query, csrf), '住院数据.xlsx');
    } catch (error) {
      onExpired(error);
      throw error;
    }
  }, [csrf, onExpired]);
  const onDirty = useCallback((dirty: boolean) => { dirtyRecord.current = dirty; }, []);
  const allowLeave = () => !dirtyRecord.current || window.confirm('有未保存的修改，确认离开吗？');
  function navigate(next: string) {
    if (!allowLeave()) return;
    setRecordId(null);
    setDraftId(null);
    if (next === 'drafts') setCreated(undefined);
    setPage(next);
  }
  useEffect(() => {
    const confirmUnload = (event: BeforeUnloadEvent) => {
      if (dirtyRecord.current) {
        event.preventDefault();
        event.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', confirmUnload);
    return () => window.removeEventListener('beforeunload', confirmUnload);
  }, []);

  async function logout() {
    if (!allowLeave()) return;
    try {
      await post('/api/auth/logout', {}, csrf);
      expire();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) expire();
      else setConnectionError('退出请求失败，请重试。');
    }
  }

  return <>
    <header className="topbar">
      <strong>临床数据工作台</strong>
      {session && <div className="top-actions">
        <span className="account-label" title={session.username}>
          <UserAvatar size={20} aria-hidden="true" />
          <span>{session.username}</span>
        </span>
        <Button kind="ghost" size="sm" onClick={() => setHelp(true)}>使用说明</Button>
        <Button kind="ghost" size="sm" onClick={() => { if (allowLeave()) setChangingPassword(true); }}>修改密码</Button>
        <Button kind="ghost" size="sm" onClick={() => void logout()}>退出</Button>
      </div>}
    </header>
    {connectionError && <SystemNotification kind="error" title={connectionError} />}
    {passwordChanged && !session && <SystemNotification kind="success" title="密码已修改，请使用新密码重新登录。" />}
    {(changingPassword || session?.mustChange) && csrf && <ChangePassword forced={session?.mustChange} csrf={csrf}
      onClose={() => { if (session?.mustChange) void logout(); else setChangingPassword(false); }}
      onChanged={() => { expire(); setPasswordChanged(true); }} onExpired={onExpired} />}
    {checking ? <p className="loading-session">正在检查会话…</p> : !session ? <Login onLogin={readSession} /> : session.mustChange ? null :
      <div className={(recordId !== null || draftId !== null) ? 'workspace workspace--record-detail' : 'workspace'}>
        <aside><nav aria-label="工作区">
          {[['records', '住院记录'], ...(admin ? [
            ['drafts', '住院登记'], ['history', '修改历史'], ['field-mapping', '字段映射'], ['users', '用户管理'],
          ] : [])].map(([key, text]) =>
            <button type="button" key={key} aria-current={page === key || (key === 'records' && page === 'imports') ? 'page' : undefined}
              onClick={() => navigate(key)}>{text}</button>)}
        </nav></aside>
        <main>
          {page !== 'drafts' && <div hidden={page !== 'records' || recordId !== null}><Records key={created} hospitalNo={created}
            admin={admin} search={search} fields={fields} revision={recordsRevision}
            csrf={session.csrfToken} onExpired={onExpired}
            onImport={() => navigate('imports')} onOpenRecord={setRecordId} onExport={exportRecords} /></div>}
          {admin && page === 'drafts' && (draftId === null ?
            <DraftList session={session} fields={fields} onExpired={onExpired} open={setDraftId} /> :
            <DraftEditor key={draftId} session={session} id={draftId} onExpired={onExpired} onDirty={onDirty}
              back={() => setDraftId(null)} submitted={(number) => {
                setDraftId(null);
                setCreated(number);
                refreshRecords();
                setPage('records');
              }} />)}
          {admin && page === 'users' && <Users session={session} onExpired={onExpired} />}
          {page === 'records' && recordId !== null && <RecordDetail key={recordId} id={recordId} readOnly={!admin} csrf={session.csrfToken}
            onBack={() => navigate('records')} onSaved={refreshRecords} onDirty={onDirty} onExpired={onExpired} />}
          {admin && <div hidden={page !== 'imports'}><Imports csrf={session.csrfToken} onCommitted={refreshRecords}
            onBack={() => navigate('records')} onExpired={onExpired} /></div>}
          {admin && page === 'history' && <History key={recordsRevision} revision={recordsRevision} onExpired={onExpired} />}
          {admin && page === 'field-mapping' && <FieldMapping onExpired={onExpired} />}
        </main>
      </div>}
    <Modal className="help-modal" passiveModal open={help} modalHeading="使用说明" onRequestClose={() => setHelp(false)}>
      <div className="help-copy">
        <section><h3>查询住院记录</h3><p>输入姓名、住院号或手术名称，也可选择日期范围并添加组合条件，然后点击「查询」。表格左下角显示结果总数，右侧可翻页。连接中断后，请重新查询确认结果。</p></section>
        <section><h3>保存常用查询</h3><p>填写条件后，点击「另存为常用查询」并命名。下次从「常用查询」选择名称，系统会填入原条件并立即查询。</p></section>
        {admin ? <>
          <section><h3>编辑记录与查看历史</h3><p>点开一条住院记录，按分组填写后点击「保存修改」。右侧可查看修改历史，Excel 导入的修改会标明文件名。</p></section>
          <section><h3>住院登记</h3><p>点击左侧「住院登记」，选择「新建草稿」并输入住院号。切换大类或返回草稿列表时自动保存。修正标记的字段后，点击「最终提交」生成住院记录。</p></section>
          <section><h3>导入 Excel</h3><p>从住院记录页右上角进入「导入 Excel」，下载模板并上传数据。查看预检结果并修正问题后再确认导入。</p></section>
        </> : <section><h3>查看住院详情</h3><p>点击查询结果中的记录，选择左侧分组查看只读字段。</p></section>}
        <section><h3>导出 Excel</h3><p>在「导出设置」中选择字段并应用，再点击「导出 Excel」下载查询结果。清除条件后可导出全部记录。常用查询和导出组合仅当前账号可见。</p></section>
      </div>
    </Modal>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
