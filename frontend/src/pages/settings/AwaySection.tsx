import { useState } from 'react'
import { useApp } from '../../App'

export function AwaySection() {
  const { me } = useApp()
  const [open, setOpen] = useState(false)
  const here = typeof window !== 'undefined' ? window.location.host : ''
  const remote = /\.ts\.net$/.test(window.location.hostname) || /^100\./.test(window.location.hostname)
  return (
    <section className="glass card">
      <div className="toolbar"><h2>Use Fiscally Fit away from home</h2>
        <span className={'small ' + (remote ? 'good' : 'muted')}>{remote ? 'You\'re connected through Tailscale' : `Home network only (${here})`}</span></div>
      <div className="small muted">Tailscale is a free private network between your own devices, so your phone can reach Fiscally Fit from anywhere
        without opening anything to the internet. Nothing in Fiscally Fit changes.</div>
      {!me?.two_step && <div className="small up">Set up two-step login above first.</div>}
      <button className="btn plain small" onClick={() => setOpen(!open)}>{open ? 'Hide the steps' : 'Show me how'}</button>
      {open && (
        <ol className="small away-steps">
          <li><b>On Unraid:</b> Apps → search <b>Tailscale</b> → install the <b>Tailscale</b> plugin. Then <b>Settings → Tailscale</b>, click
            <b> Log in</b>, and sign in with a free Tailscale account (Google, Apple or Microsoft login works).</li>
          <li><b>On your iPhone:</b> install <b>Tailscale</b> from the App Store, sign in with the same account and turn it on. Do the same on any laptop you want.</li>
          <li>In the Tailscale app, find your server and note its address. It starts with <code>100.</code>, or looks like <code>your-server.your-name.ts.net</code>.</li>
          <li>On your phone, open <code>http://&lt;that address&gt;:8282</code>. That's Fiscally Fit, from anywhere. Add it to your Home Screen.</li>
          <li>Back here, under <b>Phone notifications</b>, set <b>App address</b> to that same address, so tapping a notification opens Fiscally Fit
            away from home too. It still works at home while Tailscale is on.</li>
          <li>Optional: in the Tailscale admin page, turn on <b>MagicDNS</b> and <b>HTTPS</b>, then use <code>https://your-server.your-name.ts.net:8282</code>.</li>
        </ol>
      )}
    </section>
  )
}
