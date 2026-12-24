import { SystemNotification } from './SystemNotification';
import { Button, TextInput } from '@carbon/react';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { post } from './api';

export function Login({ onLogin }: { onLogin: () => Promise<void> }) {
  const [image, setImage] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const refresh = useCallback(async () => {
    if (lock.current) return;
    lock.current = true;
    setCode('');
    setImage('');
    try {
      const blob = await (await post('/api/auth/captcha', {})).blob();
      setImage(URL.createObjectURL(blob));
    } catch {
      setError('验证码加载失败，请点击重试。');
    } finally {
      lock.current = false;
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!image) return;
    const timer = window.setTimeout(refresh, 60_000);
    return () => {
      window.clearTimeout(timer);
      URL.revokeObjectURL(image);
    };
  }, [image, refresh]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (lock.current || busy || !image) return;
    const form = new FormData(event.currentTarget);
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      await post('/api/auth/login', {
        username: form.get('username'), password: form.get('password'), captcha: code,
      });
      await onLogin();
    } catch (err) {
      setError(err instanceof Error ? err.message : '登录失败');
      lock.current = false;
      await refresh();
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  return <main className="login">
    <form onSubmit={submit} className="login-form">
      <h1>登录临床数据工作台</h1>
      {error && <SystemNotification kind="error" title={error} />}
      <TextInput id="username" name="username" labelText="管理员账号" autoComplete="username" required />
      <TextInput id="password" name="password" labelText="密码" type="password" autoComplete="current-password" required />
      <div className="captcha-row">
        <TextInput id="captcha" labelText="图形验证码" value={code} onChange={(event) => setCode(event.target.value)} maxLength={4} required />
        <button type="button" className="captcha-refresh" aria-label="刷新图形验证码" onClick={() => void refresh()} disabled={busy}>
          {image ? <img src={image} alt="图形验证码" width={156} height={54} /> : '刷新验证码'}
        </button>
      </div>
      <Button type="submit" disabled={!image || busy}>登录</Button>
    </form>
  </main>;
}
