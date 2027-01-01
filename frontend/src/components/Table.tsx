import { useMemo, useState, type ReactNode } from 'react'

export type Column<T> = {
  key: string
  label: ReactNode
  value?: (row: T) => number | string | null | undefined
  render?: (row: T) => ReactNode
  align?: 'left' | 'right' | 'center'
  title?: string
  width?: number
}

export function Table<T>({ rows, columns, onRowClick, initialSort, initialDesc = true, rowClass, maxRows, empty }: {
  rows: T[]; columns: Column<T>[]; onRowClick?: (row: T) => void; initialSort?: string; initialDesc?: boolean
  rowClass?: (row: T) => string; maxRows?: number; empty?: ReactNode
}) {
  const [sort, setSort] = useState<string | undefined>(initialSort)
  const [desc, setDesc] = useState(initialDesc)
  const sorted = useMemo(() => {
    const col = columns.find(c => c.key === sort)
    if (!col?.value) return rows
    const v = col.value
    return [...rows].sort((a, b) => {
      const x = v(a), y = v(b)
      if (x == null && y == null) return 0
      if (x == null) return 1
      if (y == null) return -1
      const c = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))
      return desc ? -c : c
    })
  }, [rows, columns, sort, desc])
  const shown = maxRows ? sorted.slice(0, maxRows) : sorted
  return (
    <div className="table-wrap">
      <table className="grid">
        <thead>
          <tr>
            {columns.map(c => (
              <th key={c.key} title={c.title} style={{ textAlign: c.align ?? 'left', width: c.width }}
                className={c.value ? 'sortable' : ''}
                onClick={() => { if (!c.value) return; if (sort === c.key) setDesc(!desc); else { setSort(c.key); setDesc(true) } }}>
                {c.label}{sort === c.key ? (desc ? ' ▾' : ' ▴') : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.length === 0 && <tr><td colSpan={columns.length} className="muted center">{empty ?? 'No rows'}</td></tr>}
          {shown.map((r, i) => (
            <tr key={i} onClick={onRowClick ? () => onRowClick(r) : undefined}
              className={(onRowClick ? 'clickable ' : '') + (rowClass ? rowClass(r) : '')}>
              {columns.map(c => (
                <td key={c.key} style={{ textAlign: c.align ?? 'left' }}>
                  {c.render ? c.render(r) : String(c.value?.(r) ?? '—')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
