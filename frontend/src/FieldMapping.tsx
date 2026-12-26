import { Button, Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TextInput } from '@carbon/react';
import { useEffect, useState } from 'react';
import { request } from './api';
import { recordFieldLabel } from './record-format';
import { SystemNotification } from './SystemNotification';

type Mapping = {
  column: string; header: string; fieldCode: string; displayName: string; aliasOf: string | null; ignored: boolean;
};
const pageSize = 50;

export function FieldMapping({ onExpired }: { onExpired: (error: unknown) => void }) {
  const [items, setItems] = useState<Mapping[]>();
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  useEffect(() => {
    const controller = new AbortController();
    request('/api/field-mapping', { signal: controller.signal })
      .then((response) => response.json())
      .then((data: { items: Mapping[] }) => {
        if (!controller.signal.aborted) {
          setItems(data.items.map((item) => ({ ...item, displayName: recordFieldLabel(item.displayName) })));
        }
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        onExpired(reason);
        setError(reason instanceof Error ? reason.message : '读取字段映射失败。');
      });
    return () => controller.abort();
  }, [onExpired]);

  const keyword = search.trim().toLowerCase();
  const matches = items?.filter(({ column, header, fieldCode, displayName, aliasOf }) => (
    column.toLowerCase() === keyword || [header, fieldCode, displayName, aliasOf ?? '']
      .some((value) => value.toLowerCase().includes(keyword))
  )) ?? [];
  const offset = (page - 1) * pageSize;
  const visible = matches.slice(offset, offset + pageSize);

  return <section className="field-mapping" aria-labelledby="mapping-heading">
    <header className="page-head">
      <div><h1 id="mapping-heading">字段映射</h1><p>Excel 导入模板列与系统字段的对应关系（只读）</p></div>
    </header>
    <div className="mapping-search">
      <TextInput id="mapping-search" labelText="搜索模板列、原始表头、字段编号或网页显示名称"
        placeholder="例如：M、住院号、col_013" value={search}
        onChange={(event) => { setSearch(event.target.value); setPage(1); }} />
    </div>
    {error && <SystemNotification kind="error" title={error} />}
    <div className="table-scroll" aria-busy={!items && !error}>
      <Table aria-label="Excel 导入字段映射">
        <colgroup>
          <col className="mapping-template-column" />
          <col />
          <col className="mapping-field-column" />
          <col className="mapping-display-column" />
          <col className="mapping-rule-column" />
        </colgroup>
        <TableHead><TableRow>
          {['模板列', 'Excel 原始表头', '字段编号', '网页显示名称', '导入规则'].map((label) =>
            <TableHeader key={label} scope="col">{label}</TableHeader>)}
        </TableRow></TableHead>
        <TableBody>
          {visible.map((item) => {
            const rule = item.ignored ? '跳过导入' : item.aliasOf ? `别名列，校验 ${item.aliasOf}` : '写入字段';
            return <TableRow key={item.column}>
              <TableCell>{item.column}</TableCell>
              <TableCell><span className="mapping-cell-text" title={item.header}>{item.header}</span></TableCell>
              <TableCell>{item.fieldCode}</TableCell>
              <TableCell><span className="mapping-cell-text" title={item.displayName}>{item.displayName}</span></TableCell>
              <TableCell><span className="mapping-cell-text" title={rule}>{rule}</span></TableCell>
            </TableRow>;
          })}
          {!visible.length && !error && <TableRow><TableCell colSpan={5}>
            {items ? '没有匹配的映射' : '正在载入字段映射…'}
          </TableCell></TableRow>}
        </TableBody>
      </Table>
    </div>
    {items && <footer className="table-footer">
      <span role="status">{matches.length} 列{keyword && ` / 共 ${items.length} 列`}</span>
      <nav className="pagination" aria-label="字段映射分页">
        <span>{visible.length ? offset + 1 : 0}–{offset + visible.length} / {matches.length}</span>
        <Button kind="ghost" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>上一页</Button>
        <Button kind="ghost" size="sm" disabled={offset + pageSize >= matches.length}
          onClick={() => setPage(page + 1)}>下一页</Button>
      </nav>
    </footer>}
  </section>;
}
