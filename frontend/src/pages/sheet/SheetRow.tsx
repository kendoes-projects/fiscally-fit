import { KeyboardEvent, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { money, MONTHS } from '../../format'
import { Cell, Row, fmt } from './shared'

export function SheetRow({ row, index, save, moveFocus, open }: {
  row: Row; index: number
  save: (row: Row, month: number, text: string) => Promise<boolean>
  moveFocus: (from: HTMLInputElement, dRow: number) => void
  open: (row: Row, month: number) => void
}) {
  return (
    <tr>
      <td className="sticky"><span className="dot" style={{ background: row.color }} />{row.label}</td>
      {row.months.map((c, i) => (
        <td key={i} className="num cell">
          {row.editable
            ? <CellInput cell={c} r={index} c={i} onCommit={(t) => save(row, i + 1, t)} moveFocus={moveFocus}
                label={`${row.label}, ${MONTHS[i]}`} onOpen={() => open(row, i + 1)} />
            : c ? <button className="calc-link muted" onClick={() => open(row, i + 1)}
                aria-label={`${row.label}, ${MONTHS[i]}: see the transactions`}>{fmt(c.total)}</button> : ''}
        </td>
      ))}
      <td className="num">{row.total ? money(row.total) : ''}</td>
      <td className="num muted">{row.average !== null ? money(row.average) : ''}</td>
    </tr>
  )
}

export function CellInput({ cell, r, c, onCommit, moveFocus, label, onOpen }: {
  cell: Cell | null; r: number; c: number; label: string
  onCommit: (text: string) => Promise<boolean>
  onOpen: () => void
  moveFocus: (from: HTMLInputElement, dRow: number) => void
}) {
  const shown = cell ? fmt(cell.total) : ''
  const [text, setText] = useState(shown)
  const [focused, setFocused] = useState(false)
  useEffect(() => { if (!focused) setText(shown) }, [shown, focused])
  const box = useRef<HTMLInputElement>(null), opening = useRef(false)
  useLayoutEffect(() => { if (focused) box.current?.select() }, [focused])  // at once: any later and it could wipe a digit you typed

  const before = useRef('')  // what the box said when you clicked in
  const commit = async () => {
    if (text === before.current) return setText(shown)  // nothing typed: a bank charge that came in meanwhile stays
    const ok = await onCommit(text)
    if (!ok) setText(shown)
  }
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && e.altKey) {
      e.preventDefault()  // Alt+Enter: show the transactions behind this cell
      onOpen()
    } else if (e.key === 'Enter') {
      e.preventDefault()
      moveFocus(e.currentTarget, e.shiftKey ? -1 : 1)
    } else if (e.key === 'Escape') {
      before.current = text  // leaving the cell now counts as nothing typed
      e.currentTarget.blur()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      moveFocus(e.currentTarget, e.key === 'ArrowDown' ? 1 : -1)
    }
  }
  const synced = cell && cell.synced !== 0
  return (
    <span style={{ position: 'relative', display: 'block' }}>
      {synced && <button type="button" className="bank-dot" tabIndex={-1} onClick={onOpen}
        title={`Includes ${money(cell.synced)} from the bank. Click to see the charges.`}
        aria-label={`${label}: see the bank charges`} />}
      {cell?.locked && <button type="button" className="lock-mark" tabIndex={-1} onClick={onOpen}
        title="Uses your own amount: bank charges here aren't counted. Click to see them or unlock."
        aria-label={`${label}: locked to your own amount`} />}
      <input ref={box} className={`cell-input${cell?.locked ? ' locked' : ''}`} inputMode="decimal" aria-label={label} data-r={r} data-c={c} value={text}
        placeholder="–"
        onFocus={() => { setFocused(true); before.current = cell ? String(cell.total) : ''; setText(before.current) }}
        onMouseDown={() => { opening.current = !focused }}  // the click that opens a cell selects the amount, like Tab does
        onMouseUp={(e) => { if (opening.current) e.currentTarget.select(); opening.current = false }}
        onBlur={() => { setFocused(false); commit() }}
        onChange={(e) => setText(e.target.value)} onKeyDown={onKey} />
    </span>
  )
}
