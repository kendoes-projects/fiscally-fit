import { useEffect, useState } from 'react'
import { Layer, Rectangle, ResponsiveContainer, Sankey, Tooltip } from 'recharts'
import { api, CashFlowT } from '../api'
import { useApp } from '../App'
import { iso, money, money0 } from '../format'
import { Period, periodLabel, shift } from './Dashboard'

export default function CashFlow() {
  const { book } = useApp()
  const [period, setPeriod] = useState<Period>('month')
  const [anchor, setAnchor] = useState(new Date())
  const [data, setData] = useState<CashFlowT | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api.get<CashFlowT>('/api/cashflow', { book, period, anchor: iso(anchor) }).then(setData).catch((e) => setError(e.message))
  }, [book, period, anchor])

  const base = data ? Math.max(data.income, data.spending) : 0
  const height = data ? Math.max(480, data.nodes.filter((n) => n.kind === 'category').length * 62) : 480

  return (
    <>
      <div className="toolbar">
        <h1>Cash flow</h1>
        <div className="form">
          <div className="seg">
            {(['week', 'month', 'year'] as Period[]).map((p) => (
              <button key={p} className={period === p ? 'on' : ''} onClick={() => setPeriod(p)}>{p[0].toUpperCase() + p.slice(1)}</button>
            ))}
          </div>
          <div className="pill-nav">
            <button aria-label="Previous" onClick={() => setAnchor(shift(anchor, period, -1))}>‹</button>
            <span>{periodLabel(data, period, anchor)}</span>
            <button aria-label="Next" onClick={() => setAnchor(shift(anchor, period, 1))}>›</button>
          </div>
        </div>
      </div>
      {error && <div className="error">{error}</div>}
      {data && (
        <div className="tiles">
          <div className="glass tile"><div className="label">{book === 'house' ? 'Paid in' : 'Income'}</div><div className="value good">{money0(data.income)}</div></div>
          <div className="glass tile"><div className="label">Spending</div><div className="value up">{money0(data.spending)}</div></div>
          <div className="glass tile"><div className="label">{data.saved >= 0 ? 'Left over' : 'Short'}</div><div className="value">{money0(Math.abs(data.saved))}</div></div>
          {book === 'personal' && <div className="glass tile"><div className="label">Savings rate</div><div className="value">{data.savings_rate == null ? '—' : `${data.savings_rate}%`}</div></div>}
        </div>
      )}
      <section className="glass card">
        {data && data.links.length === 0 && <div className="empty">No money in or out in this period yet.</div>}
        {data && data.links.length > 0 && (
          <div className="table-scroll"><div style={{ width: '100%', minWidth: 720, height }}>
            <ResponsiveContainer>
              <Sankey data={{ nodes: data.nodes, links: data.links }} nodePadding={40} nodeWidth={12} iterations={64}
                margin={{ top: 10, right: 190, bottom: 10, left: 10 }} sort={false}
                link={{ stroke: 'rgba(160,170,200,0.28)' }}
                node={(p: NodeProps) => <FlowNode {...p} base={base} />}>
                <Tooltip formatter={(v: number) => money(v)} contentStyle={{ background: 'rgba(28,28,32,.92)', border: 'none', borderRadius: 12 }} />
              </Sankey>
            </ResponsiveContainer>
          </div></div>
        )}
        <div className="small muted">Spending is grouped by category group. Change a category's group in Rules &amp; categories.</div>
      </section>
    </>
  )
}

interface NodeProps { x: number; y: number; width: number; height: number; index: number; payload: { name: string; color: string; kind: string; value: number } }

function FlowNode({ x, y, width, height, payload, base }: NodeProps & { base: number }) {
  const pct = base > 0 ? Math.round((payload.value / base) * 1000) / 10 : 0
  const left = payload.kind === 'source'
  const tx = left ? x + width + 8 : x + width + 8
  const color = payload.kind === 'group' ? '#6D7CFF' : payload.color
  return (
    <Layer>
      <Rectangle x={x} y={y} width={width} height={Math.max(height, 2)} fill={color} fillOpacity={0.95} radius={3} />
      <text x={tx} y={y + height / 2 - 6} fill="var(--text)" fontSize={13} fontWeight={600}>{payload.name}</text>
      <text x={tx} y={y + height / 2 + 10} fill="var(--text2)" fontSize={12}>{money0(payload.value)} ({pct}%)</text>
    </Layer>
  )
}
