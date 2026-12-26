import { Button, Modal, Select, SelectItem, TextInput } from '@carbon/react';
import { useEffect, useState } from 'react';
import { post, request } from './api';
import { SystemNotification } from './SystemNotification';

type ExportField = { code: string; name: string; group: string; subgroup?: string | null };
type Preset = { id: number; name: string; fieldCodes: string[] };
type Settings = { fields: ExportField[]; presets: Preset[] };

function fieldLabel(field: ExportField) {
  return [field.group, field.subgroup, field.name].filter(Boolean).join(' / ');
}

export function ExportSettings({ fieldCodes, csrf, onApply, onClose, onExpired }: {
  fieldCodes?: string[];
  csrf?: string;
  onApply: (codes?: string[]) => void;
  onClose: () => void;
  onExpired?: (error: unknown) => void;
}) {
  const [settings, setSettings] = useState<Settings>();
  const [mode, setMode] = useState<'template' | 'custom'>(fieldCodes?.length ? 'custom' : 'template');
  const [draft, setDraft] = useState(fieldCodes ?? []);
  const [presetId, setPresetId] = useState('');
  const [fieldSearch, setFieldSearch] = useState('');
  const [name, setName] = useState('');
  const [naming, setNaming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    request('/api/export-settings', { signal: controller.signal })
      .then((response) => response.json())
      .then((value: Settings) => { if (!controller.signal.aborted) setSettings(value); })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        onExpired?.(reason);
        setError(reason instanceof Error ? reason.message : '读取导出设置失败。');
      });
    return () => controller.abort();
  }, [onExpired]);

  const selected = new Set(draft);
  const codes = settings?.fields.filter((field) => selected.has(field.code)).map((field) => field.code) ?? [];
  const keyword = fieldSearch.trim().toLowerCase();
  const matches = settings?.fields.filter((field) => (
    `${fieldLabel(field)} ${field.code}`.toLowerCase().includes(keyword)
  )).sort((first, second) => Number(selected.has(second.code)) - Number(selected.has(first.code))) ?? [];
  const preset = settings?.presets.find((item) => String(item.id) === presetId);
  const locked = busy || confirmingDelete;
  const canApply = !locked && (mode === 'template' || codes.length > 0);

  function useTemplate() {
    setMode('template');
    setDraft([]);
    setPresetId('');
    setNaming(false);
  }

  async function savePreset() {
    if (!settings || !csrf || !codes.length || !name.trim() || locked) return;
    setBusy(true);
    setMessage('');
    setError('');
    try {
      const response = await post('/api/export-settings/presets', { name: name.trim(), fieldCodes: codes }, csrf);
      const preset = await response.json() as Preset;
      setSettings({ ...settings, presets: [preset, ...settings.presets] });
      setPresetId(String(preset.id));
      setName('');
      setNaming(false);
      setMessage(`已保存「${preset.name}」`);
    } catch (reason) {
      onExpired?.(reason);
      setError(reason instanceof Error ? reason.message : '保存常用导出字段失败。');
    } finally {
      setBusy(false);
    }
  }

  async function deletePreset() {
    if (!settings || !csrf || !preset || !confirmingDelete || busy) return;
    setBusy(true);
    setMessage('');
    setError('');
    try {
      await request(`/api/export-settings/presets/${preset.id}`, {
        method: 'DELETE', headers: { 'X-CSRF-Token': csrf },
      });
      setSettings({ ...settings, presets: settings.presets.filter((item) => item.id !== preset.id) });
      setPresetId('');
      setConfirmingDelete(false);
      setMessage(`已删除「${preset.name}」`);
    } catch (reason) {
      onExpired?.(reason);
      setError(reason instanceof Error ? reason.message : '删除常用导出字段失败。');
    } finally {
      setBusy(false);
    }
  }

  return <Modal open hasScrollingContent className="filter-modal export-settings-modal" size="lg"
    modalHeading="导出设置" primaryButtonText="应用设置" secondaryButtonText="取消"
    primaryButtonDisabled={!canApply}
    onRequestClose={() => { if (!busy) onClose(); }}
    onRequestSubmit={() => { if (canApply) onApply(mode === 'custom' ? codes : undefined); }}>
    <fieldset className="export-modes" disabled={locked}>
      <legend>导出列范围</legend>
      <label>
        <input type="radio" name="export-mode" checked={mode === 'template'} onChange={useTemplate} />
        <span><strong>完整模板</strong><span>按原模板导出所有列</span></span>
      </label>
      <label>
        <input type="radio" name="export-mode" checked={mode === 'custom'} onChange={() => setMode('custom')} />
        <span><strong>自选字段</strong><span>仅导出下方勾选的列</span></span>
      </label>
    </fieldset>
    {error && <SystemNotification kind="error" title={error} />}
    {message && <SystemNotification kind="success" title={message} />}
    {!settings && !error && <p role="status">正在读取导出字段…</p>}
    {settings && <div className="export-settings-workspace">
      <section className="export-field-picker" aria-labelledby="export-fields-heading">
        <div className="export-field-heading">
          <h3 id="export-fields-heading">要导出的字段</h3>
          <span className="export-selected-count" aria-live="polite">已选 {codes.length} 个字段</span>
        </div>
        <div className="export-field-controls">
          <TextInput id="export-field-search" labelText="搜索字段或分类" hideLabel
            placeholder="搜索字段或分类" value={fieldSearch} onChange={(event) => setFieldSearch(event.target.value)} />
          {codes.length > 0 && <Button kind="ghost" size="sm" disabled={locked} onClick={() => {
            setDraft([]);
            setPresetId('');
            setNaming(false);
          }}>清空已选</Button>}
        </div>
        <div className="export-field-options" role="group" aria-label="可导出字段">
          {matches.length ? matches.map((field) => <label key={field.code}>
            <input type="checkbox" aria-label={fieldLabel(field)} checked={selected.has(field.code)} disabled={locked}
              onChange={(event) => {
                const checked = event.target.checked;
                setMode('custom');
                setDraft((current) => checked ? [...current, field.code] : current.filter((code) => code !== field.code));
                setPresetId('');
              }} />
            <span><strong>{field.name}</strong><small>{[field.group, field.subgroup].filter(Boolean).join(' / ')}</small></span>
          </label>) : <p role="status">没有匹配的字段</p>}
        </div>
      </section>
      <section className="export-presets" aria-labelledby="export-presets-heading">
        <h3 id="export-presets-heading">常用组合</h3>
        <Select id="export-preset" labelText="常用导出字段" hideLabel value={presetId} disabled={locked}
          onChange={(event) => {
            const choice = settings.presets.find((item) => String(item.id) === event.target.value);
            setPresetId(event.target.value);
            if (choice) {
              setMode('custom');
              setDraft(choice.fieldCodes);
              setFieldSearch('');
              setNaming(false);
            }
          }}>
          <SelectItem value="" text={settings.presets.length ? '选择组合并套用' : '暂无已保存的组合'} />
          {settings.presets.map((item) => <SelectItem key={item.id} value={String(item.id)} text={item.name} />)}
        </Select>
        <div className="export-preset-actions">
          <Button size="sm" kind="secondary" disabled={!codes.length || !csrf || locked || naming}
            onClick={() => setNaming(true)}>另存为常用组合</Button>
          {preset && !confirmingDelete && <Button size="sm" kind="ghost" disabled={!csrf || busy} onClick={() => {
            setNaming(false);
            setConfirmingDelete(true);
          }}>删除组合</Button>}
        </div>
        {confirmingDelete && preset && <div className="export-preset-confirm" role="group" aria-label="删除常用导出组合">
          <p>确定删除「{preset.name}」？</p>
          <div className="export-preset-actions">
            <Button size="sm" kind="ghost" disabled={busy} onClick={() => setConfirmingDelete(false)}>取消删除</Button>
            <Button size="sm" kind="danger" disabled={busy} onClick={() => void deletePreset()}>确认删除</Button>
          </div>
        </div>}
        {naming && <form className="export-preset-confirm" onSubmit={(event) => { event.preventDefault(); void savePreset(); }}>
          <TextInput id="export-preset-name" labelText="常用组合名称" placeholder="例如：住院与手术信息"
            value={name} maxLength={60} disabled={locked} onChange={(event) => setName(event.target.value)} />
          <div className="export-preset-actions">
            <Button size="sm" kind="ghost" type="button" disabled={busy} onClick={() => setNaming(false)}>取消保存</Button>
            <Button size="sm" type="submit" disabled={!codes.length || !name.trim() || !csrf || locked}>保存组合</Button>
          </div>
        </form>}
      </section>
    </div>}
    <p className="export-settings-footer-note">
      {mode === 'custom' && !codes.length ? '请勾选要导出的字段。' : '应用后，点击住院记录页的「导出 Excel」下载。'}
    </p>
  </Modal>;
}
