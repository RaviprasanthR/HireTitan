import { Button } from '@/components/ui/button'
import { prepareMikasa } from '@/features/assistant/prepared'
import {
  type Connection,
  messageRequest,
  useConnectionChange,
  useUndoRecording,
} from './connectionsApi'

/** The next sensible steps for one request, the same on the job page and the Connections tab
 * (005 FR-009, FR-018, FR-019). HireTitan never sends; these only note what the person did. */
export function ConnectionActions({ item, now }: { item: Connection; now: number }) {
  const jobId = item.job.ref.replace(/^job:/, '')
  const undo = useUndoRecording(jobId)
  const change = useConnectionChange(jobId)
  const busy = undo.isPending || change.isPending
  const error = undo.error ?? change.error
  const setStatus = (status: 'accepted' | 'gave_up') =>
    change.mutate({ id: item.id, path: 'status', json: { status } })
  const open = item.status === 'pending' || item.status === 'accepted'

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      {item.status === 'pending' && (
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={busy}
          onClick={() => setStatus('accepted')}
        >
          Accepted
        </Button>
      )}
      {item.status === 'accepted' && (
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => prepareMikasa({ text: messageRequest(item) })}
        >
          Write the message
        </Button>
      )}
      {open && (
        <Button
          type="button"
          size="sm"
          variant="ghost"
          disabled={busy}
          onClick={() => setStatus('gave_up')}
        >
          Gave up
        </Button>
      )}
      {/* Pending: Undo removes the recording (004); Accepted or Gave up: Undo the change.
          Messaged is undone with its message in the outreach history. */}
      {item.status !== 'messaged' && item.undo_until && Date.parse(item.undo_until) > now && (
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
      {error && (
        <span role="alert" className="text-sm text-danger">
          {error.message}
        </span>
      )}
    </span>
  )
}
