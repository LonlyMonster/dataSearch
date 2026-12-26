import { Button, Modal, PasswordInput, Select, SelectItem, TextInput } from '@carbon/react';
import { useEffect, useState } from 'react';
import { post, request, type Session } from './api';
import { SystemNotification } from './SystemNotification';

type User = Pick<Session, 'id' | 'username' | 'role' | 'mustChange'> & { enabled: boolean };
type Action = '新增用户' | '设置角色' | '重置密码' | '停用' | '启用' | '删除';

export function Users({ session, onExpired }: { session: Session; onExpired: (error: unknown) => void }) {
  const [users, setUsers] = useState<User[]>([]);
  const [action, setAction] = useState<Action>();
  const [target, setTarget] = useState<User>();
  const [role, setRole] = useState('user');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    request('/api/users', { signal: controller.signal }).then((response) => response.json()).then((data) => {
      if (!controller.signal.aborted) setUsers(data.items);
    }).catch((reason) => {
      if (!controller.signal.aborted) { onExpired(reason); setError(reason.message); }
    });
    return () => controller.abort();
  }, [revision, onExpired]);

  function edit(next: Action, user?: User) {
    setAction(next);
    setTarget(user);
    setRole(user?.role ?? 'user');
    setUsername(user?.username ?? '');
    setPassword('');
    setMessage('');
    setError('');
  }

  async function save() {
    if (busy) return;
    setBusy(true);
    try {
      const body = !target ? { username, role, password } : action === '设置角色' ? { role }
        : action === '重置密码' ? { password } : action === '删除' ? {} : { enabled: action === '启用' };
      await post(target ? '/api/users/' + target.id : '/api/users', body, session.csrfToken,
        !target ? 'POST' : action === '删除' ? 'DELETE' : 'PATCH');
      setAction(undefined);
      setMessage(action + '成功');
      setError('');
      setPassword('');
      setRevision((value) => value + 1);
    } catch (reason) {
      onExpired(reason);
      setError((reason as Error).message);
    } finally { setBusy(false); }
  }

  const needsPassword = !target || action === '重置密码';
  return <section className="users">
    <header className="page-head"><h1>用户管理</h1>
      <Button size="md" onClick={() => edit('新增用户')}>新增用户</Button>
    </header>
    {message && <SystemNotification kind="success" title={message} />}
    {!action && error && <SystemNotification kind="error" title={error} />}
    <div className="table-scroll">
      <table className="cds--data-table">
        <thead><tr>{['账号', '角色', '状态', '操作'].map((title) => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{users.map((user) => <tr key={user.id}>
          <td>{user.username}</td><td>{user.role === 'admin' ? '管理员' : '普通用户'}</td>
          <td>{!user.enabled ? '已停用' : user.mustChange ? '待修改密码' : '已启用'}</td>
          <td>{user.id === session.id ? '当前账号' : <>
            <Button size="sm" kind="ghost" onClick={() => edit('设置角色', user)}>设置角色</Button>
            <Button size="sm" kind="ghost" onClick={() => edit('重置密码', user)}>重置密码</Button>
            <Button size="sm" kind="ghost" onClick={() => edit(user.enabled ? '停用' : '启用', user)}>{user.enabled ? '停用' : '启用'}</Button>
            <Button size="sm" kind="danger--ghost" onClick={() => edit('删除', user)}>删除</Button>
          </>}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {action && <Modal open size="sm" className="filter-modal" modalHeading={action + (target ? ' · ' + username : '')}
      primaryButtonText={action === '删除' ? '确认删除' : '确认'} secondaryButtonText="取消"
      primaryButtonDisabled={busy || !username.trim() || (needsPassword && ([...password].length < 8 || !password.trim()))}
      danger={action === '删除' || action === '停用'} onRequestSubmit={() => void save()}
      onRequestClose={() => { if (!busy) { setPassword(''); setAction(undefined); setError(''); } }}>
      {!target && <TextInput labelText="账号" id="account-name" value={username} maxLength={128}
        onChange={(event) => setUsername(event.target.value)} />}
      {(!target || action === '设置角色') && <Select id="role" labelText="角色" value={role} onChange={(event) => setRole(event.target.value)}>
        <SelectItem value="user" text="普通用户" /><SelectItem value="admin" text="管理员" />
      </Select>}
      {needsPassword && <PasswordInput labelText="初始密码" id="initial-password" autoComplete="new-password"
        helperText="至少 8 个字符，下次登录时必须修改。" maxLength={256} value={password}
        onChange={(event) => setPassword(event.target.value)} />}
      {action === '删除' && <p>删除账号后将保留历史记录和草稿，管理员可继续处理草稿。此操作无法撤销。</p>}
      {action === '停用' && <p>停用后该用户将无法登录，已有草稿将保留。</p>}
      {action === '启用' && <p>确认恢复该用户的登录权限？</p>}
      {error && <p role="alert">{error}</p>}
    </Modal>}
  </section>;
}
