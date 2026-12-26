import { InlineNotification } from '@carbon/react';
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';

export function SystemNotification({ kind, title }: {
  kind: 'error' | 'success'; title: string;
}) {
  const [visible, setVisible] = useState(true);
  useEffect(() => {
    setVisible(true);
    const timer = window.setTimeout(() => setVisible(false), 3000);
    return () => window.clearTimeout(timer);
  }, [title, kind]);
  if (!visible) return null;
  return createPortal(
    <InlineNotification className="system-notification" kind={kind} title={title} hideCloseButton />,
    document.getElementById('system-notifications') ?? document.body,
  );
}
