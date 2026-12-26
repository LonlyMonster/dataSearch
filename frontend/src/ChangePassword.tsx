import { Modal, PasswordInput } from '@carbon/react';
import { useState } from 'react';
import { post } from './api';

export function ChangePassword({ forced, csrf, onClose, onChanged, onExpired }: {
  forced?: boolean;
  csrf: string;
  onClose: () => void;
  onChanged: () => void;
  onExpired: (error: unknown) => void;
}) {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function submit() {
    if (pending || !currentPassword || !newPassword || !confirmation) return;
    if (newPassword !== confirmation) { setError('两次输入的新密码不一致。'); return; }
    if ([...newPassword].length < 8) { setError('新密码至少需要 8 个字符。'); return; }
    setPending(true);
    setError('');
    try {
      await post('/api/auth/password', { currentPassword, newPassword }, csrf);
      onChanged();
    } catch (reason) {
      onExpired(reason);
      setError(reason instanceof Error ? reason.message : '修改密码失败，请重试。');
    } finally {
      setPending(false);
    }
  }

  return <Modal className="filter-modal" size="sm" open modalHeading={forced ? '首次登录或密码重置后，请修改密码' : '修改密码'}
    primaryButtonText={pending ? '正在保存' : '保存密码'} secondaryButtonText={forced ? '退出登录' : '取消'}
    primaryButtonDisabled={pending || !currentPassword || !newPassword || !confirmation}
    selectorPrimaryFocus="#current-password"
    onRequestSubmit={() => void submit()} onRequestClose={() => { if (!pending) onClose(); }}>
    <PasswordInput id="current-password" labelText="当前密码" autoComplete="current-password"
      showPasswordLabel="显示当前密码" hidePasswordLabel="隐藏当前密码"
      maxLength={256} value={currentPassword} disabled={pending} onChange={(event) => setCurrentPassword(event.target.value)} />
    <PasswordInput id="new-password" labelText="新密码" autoComplete="new-password"
      showPasswordLabel="显示新密码" hidePasswordLabel="隐藏新密码"
      helperText="至少 8 个字符。保存后，请使用新密码重新登录。"
      maxLength={256} value={newPassword} disabled={pending} onChange={(event) => setNewPassword(event.target.value)} />
    <PasswordInput id="confirm-password" labelText="确认新密码" autoComplete="new-password"
      showPasswordLabel="显示确认密码" hidePasswordLabel="隐藏确认密码"
      maxLength={256} value={confirmation} disabled={pending} onChange={(event) => setConfirmation(event.target.value)} />
    {error && <p role="alert">{error}</p>}
  </Modal>;
}
