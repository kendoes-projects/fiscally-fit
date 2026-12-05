// Small line icons in the style of the iBank kit (24px grid, 2px rounded strokes).
const P: Record<string, string> = {
  dashboard: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z',
  review: 'M9 12l2 2 4-4M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z',
  transactions: 'M7 7h13M17 4l3 3-3 3M17 17H4M7 14l-3 3 3 3',
  cashflow: 'M4 6h5c3 0 3 6 6 6h5M4 18h5c3 0 3-6 6-6M17 9l3 3-3 3',
  bills: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6M9 16h3',
  budgets: 'M12 3v9h9M12 3a9 9 0 1 0 9 9',
  forecast: 'M3 17l6-6 4 4 8-8M15 7h6v6',
  goals: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 12h.01',
  loans: 'M2 9l10-5 10 5-10 5zM6 11v5c3 2.5 9 2.5 12 0v-5M22 9v6',
  accounts: 'M3 7a2 2 0 0 1 2-2h13v4M3 7v11a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2zM16 14h.01',
  house: 'M3 11l9-7 9 7M5 9.5V20h5v-6h4v6h5V9.5',
  sheet: 'M4 4h16v16H4zM4 9h16M4 14h16M10 4v16',
  upkeep: 'M14.5 6.5a4 4 0 0 0-5.3 5.3L4 17l3 3 5.2-5.2a4 4 0 0 0 5.3-5.3l-2.5 2.5-2.5-.5-.5-2.5z',
  supplies: 'M5 8h14l-1.5 12h-11zM9 8a3 3 0 0 1 6 0',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8h.01',
  receipts: 'M4 8a2 2 0 0 1 2-2h2l1.5-2h5L16 6h2a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM12 16.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z',
  duplicates: 'M9 9h11v11H9zM5 15H4V4h11v1',
  ask: 'M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8zM18.5 15l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z',
  rules: 'M4 7h10M18 7h2M4 17h4M12 17h8M16 5v4M10 15v4',
  people: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c0-3.3 2.7-6 6-6s6 2.7 6 6M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14c2 .7 3 2.8 3 6',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  // categories
  cart: 'M3 4h2l2.4 11h10.2L20 7H6.2M9 20h.01M17 20h.01',
  cup: 'M5 8h11v6a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5zM16 10h1.5a2.5 2.5 0 0 1 0 5H16M8 3v2M11 3v2',
  fuel: 'M4 21V5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v16M3 21h12M4 10h10M14 8l3 2v7a1.5 1.5 0 0 0 3 0V9l-3-3',
  bag: 'M5 8h14l-1 12H6zM9 8V6a3 3 0 0 1 6 0v2',
  repeat: 'M17 2l3 3-3 3M4 11V9a4 4 0 0 1 4-4h12M7 22l-3-3 3-3M20 13v2a4 4 0 0 1-4 4H4',
  heart: 'M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z',
  briefcase: 'M4 8h16v11H4zM9 8V5h6v3M4 13h16',
  bank: 'M3 9l9-5 9 5M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 21h18',
  home: 'M3 11l9-7 9 7M5 9.5V20h14V9.5',
  arrows: 'M7 7h13M17 4l3 3-3 3M17 17H4M7 14l-3 3 3 3',
  bolt: 'M13 2L4 14h7l-1 8 9-12h-7z',
  plane: 'M2 13l20-8-8 16-2-7z',
  film: 'M4 5h16v14H4zM8 5v14M16 5v14M4 9h4M4 15h4M16 9h4M16 15h4',
  shield: 'M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z',
  gift: 'M4 10h16v10H4zM3 7h18v3H3zM12 7v13M12 7S10.5 3 8 3.5 7.5 7 12 7zM12 7s1.5-4 4-3.5S16.5 7 12 7z',
  book: 'M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 21V5M8 7h7',
  sparkle: 'M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  receipt: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
  car: 'M5 13l2-5h10l2 5M4 13h16v5H4zM7 18v2M17 18v2M7.5 15.5h.01M16.5 15.5h.01',
  paw: 'M12 20c-3 0-5-1.5-5-3.5S9.5 12 12 12s5 2.5 5 4.5-2 3.5-5 3.5zM6 10a1.5 2 0 1 0 0-.01M18 10a1.5 2 0 1 0 0-.01M9 6a1.5 2 0 1 0 0-.01M15 6a1.5 2 0 1 0 0-.01',
  wifi: 'M2 9a15 15 0 0 1 20 0M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M12 19.5h.01',
  phone: 'M7 2h10v20H7zM11 18h2',
  drop: 'M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z',
  flame: 'M12 21a6 6 0 0 0 6-6c0-4-3-6-4-10-2 2-3 4-3 6-1-1-1.5-2-1.5-3C7 10 6 12.5 6 15a6 6 0 0 0 6 6z',
  dot: 'M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
  plus: 'M12 5v14M5 12h14',
  calendar: 'M4 6h16v14H4zM4 10h16M8 3v5M16 3v5',
  debt: 'M3 6h18v12H3zM3 10h18M7 15h4',
  import: 'M12 3v12M7 10l5 5 5-5M4 17v3h16v-3',
}

export function Icon({ name, size = 18, className, style }: { name: string; size?: number; className?: string; style?: React.CSSProperties }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={1.9}
      strokeLinecap="round" strokeLinejoin="round" className={className} style={style} aria-hidden="true">
      <path d={P[name] ?? P.dot} />
    </svg>
  )
}

const CATEGORY_ICONS: [RegExp, string][] = [
  [/grocer|food|market/i, 'cart'], [/dining|restaurant|coffee|cafe/i, 'cup'], [/gas & auto|fuel|car|auto|transport/i, 'car'],
  [/shop|amazon|clothes/i, 'bag'], [/subscri|stream/i, 'repeat'], [/health|medical|fitness|pharm/i, 'heart'],
  [/paycheck|salary|income|wage/i, 'briefcase'], [/loan|debt|mortgage/i, 'bank'], [/rent|housing|home/i, 'home'],
  [/transfer|deposit|contribution|zelle/i, 'arrows'], [/electric|utilit/i, 'bolt'], [/gas \(utility\)|heat/i, 'flame'],
  [/water/i, 'drop'], [/internet|wifi/i, 'wifi'], [/phone|mobile/i, 'phone'], [/travel|flight|hotel/i, 'plane'],
  [/entertain|movie|game/i, 'film'], [/insurance/i, 'shield'], [/gift|donat|charit/i, 'gift'], [/educat|school|book/i, 'book'],
  [/personal care|beauty|hair/i, 'sparkle'], [/invest|401k|ira|stock/i, 'chart'], [/fee|tax/i, 'receipt'], [/cat|dog|pet|vet/i, 'paw'],
  [/supplies|household/i, 'supplies'], [/moving|one-time/i, 'upkeep'],
]
export const categoryIcon = (name: string | null | undefined) =>
  !name ? 'dot' : (CATEGORY_ICONS.find(([re]) => re.test(name))?.[1] ?? 'dot')

/** The kit's square category badge: icon on a tint of the category color. */
export function CategoryBadge({ name, color, size = 36 }: { name: string | null | undefined; color?: string | null; size?: number }) {
  const c = color || '#8E8E93'
  return (
    <span className="cat-badge" style={{ width: size, height: size, color: c, background: `color-mix(in srgb, ${c} 18%, transparent)` }}
      title={name ?? 'No category'}>
      <Icon name={categoryIcon(name)} size={Math.round(size * 0.5)} />
    </span>
  )
}
