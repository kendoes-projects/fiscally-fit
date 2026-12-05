// The Fiscally Fit mark: a barbell made of rising bars. The rounded tile behind it comes from the .logo CSS
// (so the Dusk theme can recolour it); this draws only the white bars and the bar they sit on.
export default function LogoMark() {
  return (
    <svg viewBox="0 0 104 104" width="100%" height="100%" aria-hidden="true">
      <rect x="8" y="49" width="88" height="6" rx="3" fill="#C9C7FF" />
      <g fill="#fff">
        <rect x="22" y="38" width="13" height="28" rx="4.5" />
        <rect x="45" y="30" width="13" height="44" rx="4.5" />
        <rect x="68" y="21" width="13" height="62" rx="4.5" />
      </g>
    </svg>
  )
}
