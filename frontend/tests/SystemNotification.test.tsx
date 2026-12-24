import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { SystemNotification } from '../src/SystemNotification';

afterEach(() => { cleanup(); vi.useRealTimers(); });

test('shows the message in the page notification area and removes it after three seconds', () => {
  vi.useFakeTimers();
  const host = document.createElement('div');
  host.id = 'system-notifications';
  document.body.appendChild(host);
  try {
    render(<SystemNotification kind="error" title="测试提示" />);
    expect(host).toContainElement(screen.getByText('测试提示'));
    act(() => vi.advanceTimersByTime(2999));
    expect(screen.getByText('测试提示')).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByText('测试提示')).not.toBeInTheDocument();
  } finally {
    cleanup();
    host.remove();
  }
});
