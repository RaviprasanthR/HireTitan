import { UserPlus } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import {
  type Connection,
  STATUS_LABEL,
  useConnectionChange,
  useJobConnections,
  useUndoRecording,
} from './connectionsApi'
import { RecordConnectionDialog } from './RecordConnectionDialog'
import { Section } from './Section'

function localToday() {
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

function when(item: Connection) {
  const label = STATUS_LABEL[item.status]
  if (item.status === 'pending') return `${label}, sent ${item.sent_on}`
  return `${label} on ${item.last_change_on}`
}

/** The LinkedIn connection requests recorded for this job (005 FR-019), with Undo while it lasts.
 * HireTitan never sends a request; these are the person's own notes. */
export function ConnectionsSection({ jobId }: { jobId: string }) {
  const connections = useJobConnections(jobId)
  const undo = useUndoRecording(jobId)
  const change = useConnectionChange(jobId)
  const busy = undo.isPending || change.isPending
  const setStatus = (id: string, status: 'accepted' | 'gave_up') =>
    change.mutate({ id, path: 'status', json: { status } })
  const [open, setOpen] = useState(false)
  const items = connections.data ?? []
  const [now] = useState(() => Date.now()) // Undo shows while it lasts at page load

  return (
    <Section title="Connection requests" icon={UserPlus} as="h2" label="Connection requests">
      {connections.isPending ? (
        <p className="text-sm text-muted-small">Loading…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted-small">No connection requests recorded yet.</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-medium">{item.contact?.name ?? item.contact_name}</span>
              {item.contact?.role && <span className="text-muted-small">{item.contact.role}</span>}
              <span>{when(item)}</span>
              {item.status === 'pending' && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={busy}
                  onClick={() => setStatus(item.id, 'accepted')}
                >
                  Accepted
                </Button>
              )}
              {(item.status === 'pending' || item.status === 'accepted') && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => setStatus(item.id, 'gave_up')}
                >
                  Gave up
                </Button>
              )}
              {/* Pending: Undo removes the recording (004); Accepted or Gave up: Undo the change.
                  Messaged is undone with its message in the outreach history. */}
              {item.status !== 'messaged' &&
                item.undo_until &&
                Date.parse(item.undo_until) > now && (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={busy}
                    onClick={() =>
                      item.status === 'pending'
                        ? undo.mutate(item.outreach_record_id)
                        : change.mutate({ id: item.id, path: 'undo' })
                    }
                  >
                    Undo
                  </Button>
                )}
            </li>
          ))}
        </ul>
      )}
      {(undo.error ?? change.error) && (
        <p role="alert" className="text-sm text-danger">
          {(undo.error ?? change.error)?.message}
        </p>
      )}
      {open ? (
        <RecordConnectionDialog
          jobId={jobId}
          today={localToday()}
          onDone={() => setOpen(false)}
          onCancel={() => setOpen(false)}
        />
      ) : (
        <Button type="button" size="sm" variant="outline" onClick={() => setOpen(true)}>
          Record a connection request
        </Button>
      )}
    </Section>
  )
}
