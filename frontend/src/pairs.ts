import { Tx } from './api'

/** A transfer between two of your own accounts shows up once in each account. Pair the two sides so the list can
 *  show it as one move: same amount out and in, different accounts, within 4 days, and filed as a transfer. */
export type Row = { kind: 'tx'; t: Tx } | { kind: 'pair'; out: Tx; in: Tx }

const days = (a: string, b: string) => Math.abs(new Date(a).getTime() - new Date(b).getTime()) / 86400000

export function pairTransfers(items: Tx[], isTransfer: (t: Tx) => boolean): Row[] {
  const used = new Set<number>()
  const partner = new Map<number, Tx>()
  const ins = items.filter((t) => t.amount > 0 && isTransfer(t))
  for (const o of items) {
    if (o.amount >= 0 || !isTransfer(o)) continue
    const m = ins.find((i) => !used.has(i.id) && Math.abs(i.amount + o.amount) < 0.005 && i.account_id !== o.account_id && days(i.posted, o.posted) <= 4)
    if (m) { used.add(m.id); used.add(o.id); partner.set(o.id, m) }
  }
  const out: Row[] = []
  for (const t of items) {
    if (partner.has(t.id)) out.push({ kind: 'pair', out: t, in: partner.get(t.id)! })
    else if (!used.has(t.id)) out.push({ kind: 'tx', t })
  }
  return out
}
