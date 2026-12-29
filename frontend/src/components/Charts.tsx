import { useState } from 'react'
import { Area, Bar, CartesianGrid, Cell, ComposedChart, Legend, Line, Pie, PieChart, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { CatAmount } from '../api'
import { money, money0 } from '../format'

const tooltipStyle = {
  background: 'var(--tooltip-bg)', border: '1px solid var(--border)', borderRadius: 14, color: 'var(--text)',
  boxShadow: '0 10px 30px rgba(20, 14, 80, 0.25)', fontFamily: 'Poppins, system-ui, sans-serif', fontSize: 13,
}

export function Donut({ data, total, label, onPick }: { data: CatAmount[]; total: number; label: string; onPick?: (name: string) => void }) {
  const spent = data.filter((c) => c.amount > 0)
  const back = data.reduce((s, c) => s + Math.min(0, c.amount), 0)  // categories where refunds outweigh spending
  const top = spent.slice(0, 7)
  const rest = spent.slice(7).reduce((s, c) => s + c.amount, 0)
  const slices = rest > 0 ? [...top, { name: 'Everything else', color: '#8E8E93', amount: rest }] : top
  if (!slices.length) return <div className="empty">Nothing spent in this period yet.</div>
  return (
    <div style={{ display: 'flex', gap: 20, alignItems: 'center', flexWrap: 'wrap' }}>
      <div style={{ width: 180, height: 180, position: 'relative' }} role="img" aria-label={`${label} by category`}>
        <ResponsiveContainer>
          <PieChart>
            <Pie data={slices} dataKey="amount" nameKey="name" innerRadius={58} outerRadius={84}
              stroke="none" paddingAngle={1} isAnimationActive>
              {slices.map((s) => <Cell key={s.name} fill={s.color} />)}
            </Pie>
            <Tooltip contentStyle={tooltipStyle} itemStyle={{ color: '#fff' }} formatter={(v: number) => money(v)} />
          </PieChart>
        </ResponsiveContainer>
        <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', pointerEvents: 'none', textAlign: 'center' }}>
          <div><div className="muted small">{label}</div><div style={{ fontWeight: 700, fontSize: 19 }}>{money0(total)}</div></div>
        </div>
      </div>
      <div className="legend">
        {slices.map((s) => (
          <div key={s.name} className={onPick && top.includes(s) ? 'pick' : ''} onClick={() => top.includes(s) && onPick?.(s.name)}>
            <span><span className="dot" style={{ background: s.color }} />{s.name}</span><span>{money(s.amount)}</span>
          </div>
        ))}
        {back < 0 && <div className="good"><span><span className="dot" style={{ background: 'var(--green)' }} />Refunds</span><span>{money(back)}</span></div>}
      </div>
    </div>
  )
}

export interface LineSpec { key: string; name: string; color: string; area?: boolean; dash?: boolean }

let gid = 0
/** The peak marker: a dot with a pill showing the value (from the card-animation design). */
function PeakPill({ cx, cy, value, color, flip }: { cx?: number; cy?: number; value: number; color: string; flip: boolean }) {
  if (cx == null || cy == null) return null
  const text = money0(value)
  const w = text.length * 7.6 + 18
  return (
    <g className="peak-pill">
      <circle cx={cx} cy={cy} r={5} fill="#fff" stroke={color} strokeWidth={2.5} />
      <g transform={`translate(${flip ? cx - w - 14 : cx + 10}, ${cy - 12})`}>
        <path d={`M-4 12 L2 8 L2 16 Z`} fill={color} transform={flip ? `translate(${w + 6}, 0) scale(-1,1)` : undefined} />
        <rect x={2} y={0} width={w} height={24} rx={12} fill={color} />
        <text x={2 + w / 2} y={16} textAnchor="middle" fill="#fff" fontSize={12} fontWeight={600}>{text}</text>
      </g>
    </g>
  )
}

/** Line chart with an optional fading area under a line, and a pill on the highest point
 *  of the `peak` line. */
export function Trend({ data, lines, xKey = 'label', height = 240, peak }: {
  data: object[]; lines: LineSpec[]; xKey?: string; height?: number; peak?: string
}) {
  const [id] = useState(() => `t${++gid}`)
  const rows = data as Record<string, number | string | null>[]
  type Top = { x: string | number; y: number; i: number }
  const top: Top | null = !peak ? null : rows.reduce<Top | null>((best, r, i) => {
    const v = r[peak]
    return typeof v === 'number' && (!best || v > best.y) ? { x: r[xKey] as string, y: v, i } : best
  }, null)
  const flip = !!top && top.i > rows.length * 0.6
  const peakColor = lines.find((l) => l.key === peak)?.color ?? 'var(--accent2)'
  return (
    <div style={{ width: '100%', height }} className="trend">
      <ResponsiveContainer>
        <ComposedChart data={data} margin={{ top: 22, right: 16, bottom: 0, left: 0 }}>
          <defs>
            {lines.map((l) => (
              <linearGradient key={l.key} id={`${id}-${l.key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={l.color} stopOpacity={0.18} /><stop offset="100%" stopColor={l.color} stopOpacity={0} />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid stroke="rgba(128,128,128,0.15)" vertical={false} strokeDasharray="3 5" />
          <XAxis dataKey={xKey} tick={{ fill: 'var(--text2)', fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis tick={{ fill: 'var(--text2)', fontSize: 11 }} axisLine={false} tickLine={false} width={64}
            tickFormatter={(v: number) => money0(v)} />
          <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => money(v)} cursor={{ stroke: 'var(--text2)', strokeDasharray: '3 4' }} />
          {lines.filter((l) => l.area).map((l) => (
            <Area key={'a' + l.key} type="monotone" dataKey={l.key} stroke="none" fill={`url(#${id}-${l.key})`} connectNulls
              legendType="none" tooltipType="none" isAnimationActive />
          ))}
          {lines.map((l) => (
            <Line key={l.key} type="monotone" dataKey={l.key} name={l.name} stroke={l.color} strokeWidth={3} dot={false} strokeDasharray={l.dash ? '6 5' : undefined}
              connectNulls activeDot={{ r: 5, fill: '#fff', stroke: l.color, strokeWidth: 2.5 }} />
          ))}
          {top && <ReferenceDot x={top.x} y={top.y} r={0} ifOverflow="visible"
            shape={(p: { cx?: number; cy?: number }) => <PeakPill cx={p.cx} cy={p.cy} value={top!.y} color={peakColor} flip={flip} />} />}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

export interface BarSpec { key: string; name: string; color: string; stack?: string }

/** Stacked bars (left axis) with an optional line on its own right axis, e.g. principal vs interest + balance. */
export function StackBars({ data, bars, line, xKey = 'label', height = 260 }: {
  data: object[]; bars: BarSpec[]; line?: LineSpec; xKey?: string; height?: number
}) {
  return (
    <div style={{ width: '100%', height }}>
      <ResponsiveContainer>
        <ComposedChart data={data} margin={{ top: 10, right: line ? 4 : 10, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="rgba(128,128,128,0.15)" vertical={false} />
          <XAxis dataKey={xKey} tick={{ fill: 'var(--text2)', fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis yAxisId="l" tick={{ fill: 'var(--text2)', fontSize: 11 }} axisLine={false} tickLine={false} width={64}
            tickFormatter={(v: number) => money0(v)} />
          {line && <YAxis yAxisId="r" orientation="right" tick={{ fill: 'var(--text2)', fontSize: 11 }} axisLine={false} tickLine={false}
            width={70} tickFormatter={(v: number) => money0(v)} />}
          <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => money(v)} cursor={{ fill: 'rgba(128,128,128,0.08)' }} />
          <Legend wrapperStyle={{ fontSize: 12, color: 'var(--text2)' }} />
          {bars.map((b) => <Bar key={b.key} yAxisId="l" dataKey={b.key} name={b.name} fill={b.color} stackId={b.stack ?? 's'} radius={[3, 3, 0, 0]} maxBarSize={34} />)}
          {line && <Line yAxisId="r" type="monotone" dataKey={line.key} name={line.name} stroke={line.color} strokeWidth={2.5} dot={false} connectNulls />}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}
