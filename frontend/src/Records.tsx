import { SystemNotification } from './SystemNotification';
import { ExportSettings } from './ExportSettings';
import {
  Button, Modal, MultiSelect, Select, SelectItem, Table, TableBody, TableCell,
  TableHead, TableHeader, TableRow, TextInput,
} from '@carbon/react';
import { createColumnHelper, flexRender, getCoreRowModel, useReactTable } from '@tanstack/react-table';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { post, request } from './api';

export type Filter = { fieldCode: string; operator: string; value: string | string[] | null };
type FieldInfo = { fieldCode: string; displayName: string; kind: string; options?: Record<string, string> };
export type Search = {
  keyword: string; surgeryDateFrom: string | null; surgeryDateTo: string | null;
  filters: Filter[]; page: number; pageSize: 20 | 50 | 100;
  sortField: string; sortDirection: 'asc' | 'desc';
};
type Row = { id: number; version: number; values: Record<string, string | null> };
export type SearchResult = { items: Row[]; total: number };
export type ExportQuery = Search & { fieldCodes?: string[] };
type SavedQuery = { id: number; name: string; conditions: Omit<Search, 'page' | 'pageSize'> };
const initial: Search = {
  keyword: '', surgeryDateFrom: null, surgeryDateTo: null, filters: [],
  page: 1, pageSize: 20, sortField: 'col_016', sortDirection: 'desc',
};
const column = createColumnHelper<Row>();
const columns = [
  ['col_002', '姓名'], ['col_013', '住院号'], ['col_005', '手术种类'], ['col_449', '术前心电图'],
  ['col_453', '术后随访心电图（1个月）'], ['col_457', '术后随访心电图（3个月）'],
  ['col_461', '术后随访心电图（6个月）'],
].map(([id, label]) => {
  const qualifierStart = label.indexOf('（');
  return column.accessor((row) => row.values[id], {
    id,
    header: qualifierStart === -1 ? label : () => <>
      {label.slice(0, qualifierStart)}<wbr />
      <span className="sort-heading-qualifier">{label.slice(qualifierStart)}</span>
    </>,
    cell: (cell) => <span title={cell.getValue() ?? undefined}>{cell.getValue() ?? '–'}</span>,
  });
});
const operators = [
  ['eq', '等于'], ['ne', '不等于'], ['contains', '包含'], ['starts_with', '开头为'],
  ['gt', '大于'], ['gte', '大于等于'], ['lt', '小于'], ['lte', '小于等于'], ['is_empty', '为空'],
  ['between', '介于'], ['in', '属于任一项'],
];

export function Records({ search, fields, onImport, onExport, onOpenRecord, csrf, onExpired, revision = 0 }: {
  search: (params: Search) => Promise<SearchResult>;
  fields: FieldInfo[];
  onImport: () => void;
  onExport?: (params: ExportQuery) => Promise<void>;
  onOpenRecord?: (id: number) => void;
  csrf?: string;
  onExpired?: (error: unknown) => void;
  revision?: number;
}) {
  const [draft, setDraft] = useState(initial);
  const [query, setQuery] = useState(initial);
  const [result, setResult] = useState<SearchResult>({ items: [], total: 0 });
  const [pending, setPending] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [exportSettingsOpen, setExportSettingsOpen] = useState(false);
  const [exportFields, setExportFields] = useState<string[]>();
  const [error, setError] = useState('');
  const [filterOpen, setFilterOpen] = useState(false);
  const [condition, setCondition] = useState<Filter>({ fieldCode: '', operator: 'eq', value: '' });
  const [saved, setSaved] = useState<SavedQuery[]>([]);
  const [savedOpen, setSavedOpen] = useState(false);
  const [loadingSaved, setLoadingSaved] = useState(false);
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const [savingQuery, setSavingQuery] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<SavedQuery>();
  const [deletingQuery, setDeletingQuery] = useState(false);
  const [savedMessage, setSavedMessage] = useState('');
  const savedTrigger = useRef<HTMLButtonElement>(null);
  const savedControl = useRef<HTMLDivElement>(null);
  const table = useReactTable({ data: result.items, columns, getCoreRowModel: getCoreRowModel() });

  useEffect(() => {
    let current = true;
    setPending(true);
    setError('');
    search(query).then(
      (data) => { if (current) setResult(data); },
      (err) => { if (current) setError(err instanceof Error ? err.message : '查询失败'); },
    ).finally(() => { if (current) setPending(false); });
    return () => { current = false; };
  }, [query, search, revision]);

  useEffect(() => {
    if (!savedOpen) return;
    const closeOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !savedControl.current?.contains(event.target)) setSavedOpen(false);
    };
    document.addEventListener('pointerdown', closeOutside);
    return () => document.removeEventListener('pointerdown', closeOutside);
  }, [savedOpen]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (draft.surgeryDateFrom && draft.surgeryDateTo && draft.surgeryDateFrom > draft.surgeryDateTo) {
      setError('手术日期开始不能晚于结束。');
      return;
    }
    setQuery({ ...draft, page: 1 });
  }

  async function toggleSaved() {
    if (savedOpen) {
      setSavedOpen(false);
      return;
    }
    setSavedOpen(true);
    if (!csrf) return;
    setLoadingSaved(true);
    setError('');
    try {
      const value = await (await request('/api/saved-queries')).json() as { items: SavedQuery[] };
      setSaved(value.items);
    } catch (reason) {
      onExpired?.(reason);
      setError(reason instanceof Error ? reason.message : '读取常用查询失败。');
    } finally {
      setLoadingSaved(false);
    }
  }

  function applySaved(item: SavedQuery) {
    const next: Search = { ...item.conditions, page: 1, pageSize: query.pageSize };
    setDraft(next);
    setQuery(next);
    setSavedMessage('');
    setSavedOpen(false);
    savedTrigger.current?.focus();
  }

  async function saveQuery(event: FormEvent) {
    event.preventDefault();
    if (!csrf || savingQuery || !name.trim()) return;
    setSavingQuery(true);
    setError('');
    try {
      const response = await post('/api/saved-queries', { name: name.trim(), conditions: draft }, csrf);
      const item = await response.json() as SavedQuery;
      setSaved((items) => [item, ...items]);
      setSavedMessage(`已保存「${item.name}」`);
      setNaming(false);
      setName('');
    } catch (reason) {
      onExpired?.(reason);
      setError(reason instanceof Error ? reason.message : '保存常用查询失败。');
    } finally {
      setSavingQuery(false);
    }
  }

  async function exportResults() {
    if (!onExport) return;
    setExporting(true);
    setError('');
    try {
      await onExport(exportFields ? { ...query, fieldCodes: exportFields } : query);
    } catch (err) {
      setError(err instanceof Error ? err.message : '导出失败');
    } finally {
      setExporting(false);
    }
  }

  async function deleteSavedQuery() {
    if (!csrf || !deleteTarget || deletingQuery) return;
    setDeletingQuery(true);
    setError('');
    try {
      await request(`/api/saved-queries/${deleteTarget.id}`, {
        method: 'DELETE', headers: { 'X-CSRF-Token': csrf },
      });
      setSaved((items) => items.filter((item) => item.id !== deleteTarget.id));
      setSavedMessage(`已删除「${deleteTarget.name}」`);
      setDeleteTarget(undefined);
      savedTrigger.current?.focus();
    } catch (reason) {
      onExpired?.(reason);
      setError(reason instanceof Error ? reason.message : '删除常用查询失败。');
    } finally {
      setDeletingQuery(false);
    }
  }

  const pages = Math.max(1, Math.ceil(result.total / query.pageSize));
  const first = result.total ? (query.page - 1) * query.pageSize + 1 : 0;
  const last = Math.min(query.page * query.pageSize, result.total);
  const field = fields.find((candidate) => candidate.fieldCode === condition.fieldCode);
  const kind = field?.kind;
  const choices = Object.entries(field?.options ?? {}).map(([id, text]) => ({ id, text }));
  const allowed = kind === 'text' ? ['eq', 'contains', 'starts_with', 'is_empty']
    : kind === 'enum' ? ['in', 'is_empty'] : ['eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'between', 'is_empty'];
  const range = Array.isArray(condition.value) ? condition.value : ['', ''];
  const canAdd = !!field && (condition.operator === 'is_empty' || (
    Array.isArray(condition.value) ? condition.value.length > 0 && condition.value.every(Boolean) : !!condition.value
  ));
  const hasConditions = !!(draft.keyword.trim() || draft.surgeryDateFrom || draft.surgeryDateTo || draft.filters.length);
  return <section className="query-workspace" aria-labelledby="records-heading">
    <header className="page-head">
      <div><h1 id="records-heading">住院记录</h1><p>默认按入院日期从新到旧排列</p></div>
      <div className="page-actions">
        <Button kind="primary" size="md" onClick={onImport}>导入 Excel</Button>
        <Button kind="secondary" size="md" disabled={!onExport || exporting}
          onClick={() => setExportSettingsOpen(true)} aria-haspopup="dialog">
          导出设置
        </Button>
        <Button kind="secondary" size="md" onClick={() => void exportResults()} disabled={!onExport || pending || exporting}>
          {exporting ? '正在导出' : '导出 Excel'}
        </Button>
      </div>
    </header>
    {exportSettingsOpen && <ExportSettings fieldCodes={exportFields} csrf={csrf} onExpired={onExpired}
      onClose={() => setExportSettingsOpen(false)} onApply={(codes) => {
        setExportFields(codes);
        setExportSettingsOpen(false);
      }} />}
    {error && <SystemNotification kind="error" title={error} />}
    <form className="search-bar" onSubmit={submit}>
      <TextInput id="keyword" labelText="全局关键字" placeholder="住院号、姓名、手术名称" value={draft.keyword}
        onChange={(event) => setDraft({ ...draft, keyword: event.target.value })} />
      <TextInput id="date-from" labelText="手术日期开始" type="date" value={draft.surgeryDateFrom ?? ''}
        onChange={(event) => setDraft({ ...draft, surgeryDateFrom: event.target.value || null })} />
      <TextInput id="date-to" labelText="手术日期结束" type="date" value={draft.surgeryDateTo ?? ''}
        onChange={(event) => setDraft({ ...draft, surgeryDateTo: event.target.value || null })} />
      <div className="search-actions">
      <Button type="button" kind="secondary" size="md" onClick={() => setFilterOpen(true)} disabled={!fields.length}>组合筛选</Button>
      <div className="saved-query-control" ref={savedControl} onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setSavedOpen(false);
      }} onKeyDown={(event) => {
        if (event.key === 'Escape' && savedOpen) { setSavedOpen(false); savedTrigger.current?.focus(); }
      }}>
        <Button ref={savedTrigger} type="button" size="md" disabled={!csrf}
          aria-expanded={savedOpen} aria-controls="saved-query-options" onClick={() => void toggleSaved()}>
          常用查询 <span aria-hidden="true" className="saved-caret">▾</span>
        </Button>
        {savedOpen && <div id="saved-query-options" className="saved-query-options" aria-label="已保存的常用查询">
          {loadingSaved ? <p role="status">正在读取…</p> : saved.length ? <ul>
            {saved.map((item) => <li key={item.id}>
              <button type="button" onClick={() => applySaved(item)} title={item.name}>{item.name}</button>
              <button type="button" className="saved-query-delete" aria-label={`删除常用查询 ${item.name}`}
                onClick={() => {
                  savedTrigger.current?.focus();
                  setSavedOpen(false);
                  setSavedMessage('');
                  setDeleteTarget(item);
                }}>删除</button>
            </li>)}
          </ul> : <p>暂无已保存的查询</p>}
        </div>}
      </div>
      <Button size="md" type="submit">查询</Button>
      </div>
    </form>
    <Modal open={!!deleteTarget} className="filter-modal" size="sm" modalHeading="删除常用查询" danger
      primaryButtonText={deletingQuery ? '正在删除' : '确认删除'} secondaryButtonText="取消"
      primaryButtonDisabled={deletingQuery} selectorPrimaryFocus=".cds--btn--secondary"
      onRequestClose={() => { if (!deletingQuery) setDeleteTarget(undefined); }}
      onRequestSubmit={() => void deleteSavedQuery()}>
      <p>确定删除「{deleteTarget?.name}」？</p>
    </Modal>
    <div className="filter-strip">
      {draft.keyword.trim() && <span className="query-chip">关键字 · {draft.keyword.trim()}</span>}
      {(draft.surgeryDateFrom || draft.surgeryDateTo) && <span className="query-chip">
        手术日期 · {draft.surgeryDateFrom || '不限'} 至 {draft.surgeryDateTo || '不限'}
      </span>}
      {draft.filters.map((filter, index) => <Button key={index} kind="ghost" size="sm" className="filter-chip"
        aria-label={`移除筛选条件 ${index + 1}`}
        onClick={() => setDraft({ ...draft, filters: draft.filters.filter((_, i) => i !== index) })}>
        {index > 0 && '并且 · '}{fields.find((f) => f.fieldCode === filter.fieldCode)?.displayName}
        {' '}{operators.find(([id]) => id === filter.operator)?.[1]} {Array.isArray(filter.value)
          ? filter.value.map((item) => fields.find((entry) => entry.fieldCode === filter.fieldCode)?.options?.[item] ?? item)
            .join(filter.operator === 'between' ? ' 至 ' : ' 或 ')
          : filter.value} ×
      </Button>)}
      <Button kind="ghost" size="sm" className="filter-action" onClick={() => {
        setDraft(initial); setQuery({ ...initial }); setSavedMessage('');
      }}>清除全部</Button>
      <Button kind="ghost" size="sm" className="filter-action" disabled={!csrf || !hasConditions}
        onClick={() => { setNaming(true); setSavedMessage(''); }}>另存为常用查询</Button>
      {savedMessage && <SystemNotification kind="success" title={savedMessage} />}
    </div>
    {naming && <form className="save-query-form" onSubmit={saveQuery}
      onKeyDown={(event) => { if (event.key === 'Escape' && !savingQuery) setNaming(false); }}>
      <TextInput id="saved-query-name" labelText="常用查询名称" placeholder="例如：近期瓣膜手术"
        value={name} maxLength={60} autoFocus onChange={(event) => setName(event.target.value)} />
      <Button size="sm" type="submit" disabled={!name.trim() || !hasConditions || savingQuery}>确认</Button>
      <Button size="sm" kind="ghost" type="button" disabled={savingQuery} onClick={() => setNaming(false)}>取消</Button>
    </form>}
    <div className="table-scroll" aria-busy={pending}>
      <Table aria-label="住院记录查询结果">
        <TableHead>{table.getHeaderGroups().map((group) => <TableRow key={group.id}>
          {group.headers.map((header) => {
            const sorted = query.sortField === header.column.id;
            const sort = query.sortDirection === 'asc' ? 'ascending' : 'descending';
            return <TableHeader key={header.id} scope="col" aria-sort={sorted ? sort : undefined}>
              <button className="sort-heading" type="button" onClick={() => {
                const sortDirection = sorted && query.sortDirection === 'asc' ? 'desc' : 'asc';
                const sortField = header.column.id;
                setDraft({ ...draft, sortField, sortDirection });
                setQuery({ ...query, sortField, sortDirection, page: 1 });
              }}>
                {flexRender(header.column.columnDef.header, header.getContext())}
                {sorted && <span aria-hidden="true">{sort === 'ascending' ? ' ↑' : ' ↓'}</span>}
              </button>
            </TableHeader>;
          })}
        </TableRow>)}</TableHead>
        <TableBody>
          {pending ? <TableRow><TableCell colSpan={7}>正在查询…</TableCell></TableRow> :
            table.getRowModel().rows.map((row) => <TableRow key={row.original.id}
              onClick={onOpenRecord ? () => onOpenRecord(row.original.id) : undefined}>
              {row.getVisibleCells().map((cell) => <TableCell key={cell.id}>
                {cell.column.id === 'col_002' && onOpenRecord
                  ? <button type="button" className="record-link" aria-label={`打开住院记录 ${row.original.values.col_013 ?? row.original.id}`}
                    onClick={(event) => { event.stopPropagation(); onOpenRecord(row.original.id); }}>
                    {row.original.values.col_002 || '查看详情'}
                  </button>
                  : cell.column.id === 'col_005'
                    ? fields.find((candidate) => candidate.fieldCode === 'col_005')?.options?.[row.original.values.col_005 ?? '']
                      ?? flexRender(cell.column.columnDef.cell, cell.getContext())
                    : flexRender(cell.column.columnDef.cell, cell.getContext())}
              </TableCell>)}
            </TableRow>)}
          {!pending && !result.items.length && !error && <TableRow><TableCell colSpan={7} className="query-empty">
            {query.keyword || query.filters.length || query.surgeryDateFrom || query.surgeryDateTo
              ? '没有符合当前筛选条件的记录' : '尚无住院记录'}
          </TableCell></TableRow>}
        </TableBody>
      </Table>
    </div>
    <footer className="table-footer">
      <span className="result-total" role="status">{pending ? '正在统计' : <><strong>{result.total}</strong> 条结果</>}</span>
      <nav aria-label="查询结果分页" className="pagination">
        <Select id="page-size" inline labelText="每页" value={query.pageSize} onChange={(event) => {
          const pageSize = Number(event.target.value) as Search['pageSize'];
          setDraft({ ...draft, pageSize }); setQuery({ ...query, page: 1, pageSize });
        }}>
          {[20, 50, 100].map((size) => <SelectItem key={size} value={size} text={`${size} 条`} />)}
        </Select>
        <span>{first}–{last} / {result.total}</span>
        <Button kind="ghost" size="sm" disabled={pending || query.page <= 1} onClick={() => setQuery({ ...query, page: query.page - 1 })}>上一页</Button>
        <Button kind="ghost" size="sm" disabled={pending || query.page >= pages} onClick={() => setQuery({ ...query, page: query.page + 1 })}>下一页</Button>
      </nav>
    </footer>
    <Modal className="filter-modal" size="sm" open={filterOpen} modalHeading="组合筛选" primaryButtonText="添加条件" secondaryButtonText="取消"
      primaryButtonDisabled={!canAdd}
      onRequestClose={() => setFilterOpen(false)} onRequestSubmit={() => {
        setDraft({ ...draft, filters: [...draft.filters, { ...condition, value: condition.operator === 'is_empty' ? null : condition.value }] });
        setCondition({ fieldCode: '', operator: 'eq', value: '' });
        setFilterOpen(false);
      }}>
      <Select id="filter-field" labelText="字段" value={condition.fieldCode}
        onChange={(event) => {
          const fieldCode = event.target.value;
          const enumeration = fields.find((item) => item.fieldCode === fieldCode)?.kind === 'enum';
          setCondition({ fieldCode, operator: enumeration ? 'in' : 'eq', value: enumeration ? [] : '' });
        }}>
        <SelectItem value="" text="请选择字段" />
        {fields.map((field) => <SelectItem key={field.fieldCode} value={field.fieldCode} text={field.displayName} />)}
      </Select>
      <Select id="filter-operation" labelText="条件" value={condition.operator}
        onChange={(event) => {
          const operator = event.target.value;
          setCondition({ ...condition, operator, value: operator === 'between' ? ['', ''] : operator === 'in' ? [] : '' });
        }}>
        {operators.filter(([op]) => allowed.includes(op)).map(([op, label]) => <SelectItem key={op} value={op} text={label} />)}
      </Select>
      {condition.operator === 'in' ? <MultiSelect
        key={condition.fieldCode} id="filter-enum" titleText="允许值" label="选择一项或多项"
        items={choices} itemToString={(item) => item?.text ?? ''}
        onChange={({ selectedItems }) => setCondition((current) => ({ ...current, value: (selectedItems ?? []).map((item) => item.id) }))} />
        : condition.operator === 'between' ? <div className="filter-range">
          {['下限', '上限'].map((label, index) => <TextInput key={label} id={`filter-range-${index}`}
            labelText={label} type={kind === 'date' ? 'date' : 'text'} value={range[index] ?? ''}
            onChange={(event) => setCondition({ ...condition,
              value: range.map((value, current) => current === index ? event.target.value : value) })} />)}
        </div> : condition.operator !== 'is_empty' && <TextInput id="filter-value" labelText="筛选值" type={kind === 'date' ? 'date' : 'text'}
          value={typeof condition.value === 'string' ? condition.value : ''}
          onChange={(event) => setCondition({ ...condition, value: event.target.value })} />}
    </Modal>
  </section>;
}
