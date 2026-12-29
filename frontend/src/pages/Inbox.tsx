import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, InboxItem } from '../api'
import { useApp } from '../App'
import { when } from '../format'

export default function Inbox() {
  const { reloadInbox } = useApp()
  const [items, setItems] = useState<InboxItem[] | null>(null)
  useEffect(() => {
    api.get<{ items: InboxItem[] }>('/api/inbox').then((r) => {
      setItems(r.items)
      api.post('/api/inbox/read').then(reloadInbox)
    })
  }, [reloadInbox])
  return (
    <>
      <h1>Notifications</h1>
      <div className="small muted">Everything the app has flagged. With phone notifications on (Settings), these also go to your phone.</div>
      <section className="glass card" style={{ padding: '6px 0' }}>
        {items && items.length === 0 && <div className="empty">Nothing yet.</div>}
        {items?.map((n) => (
          <div className="tx" key={n.id}>
            {!n.read && <span className="status-dot soon" aria-label="New" />}
            <div className="who">
              <div className="name">{n.title}</div>
              <div className="raw" style={{ whiteSpace: 'pre-wrap' }}>{n.body}</div>
              <div className="small muted">{n.created_at ? when(n.created_at) : ''}</div>
            </div>
            {n.link && <Link className="btn plain small" style={{ display: 'grid', placeItems: 'center' }} to={n.link}>Open</Link>}
          </div>
        ))}
      </section>
    </>
  )
}
