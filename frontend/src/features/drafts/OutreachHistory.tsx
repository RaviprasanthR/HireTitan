import { Button } from '@/components/ui/button'
import { type Outreach, useOutreach, useUndoOutreach } from './api'

const CHANNEL: Record<string, string> = {
  email: 'Email',
  linkedin_message: 'LinkedIn message',
  connection_request: 'Connection request',
}

function said(item: Outreach) {
  const what = CHANNEL[item.channel] ?? item.channel
  const purpose = item.purpose
    ? ` (${item.purpose === 'application' ? 'application' : 'question'})`
    : ''
  return `${what}${purpose}, sent on ${item.sent_on}`
}

/** What the person recorded sending for this job, newest first, each with Undo (004 FR-025).
 * HireTitan never sends anything; these are the person's own notes. */
export function OutreachHistory({ jobId }: { jobId: string }) {
  const outreach = useOutreach(jobId)
  const undo = useUndoOutreach(jobId)
  const items = (outreach.data?.items ?? []).filter((item) => !item.undone)
  if (items.length === 0) return null
  return (
    <section aria-label="What you sent" className="ht-detail-card space-y-2">
      <h2 className="ht-detail-heading">What you sent</h2>
      <ul className="space-y-1 text-sm">
        {items.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-2">
            <span>{said(item)}</span>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={undo.isPending}
              onClick={() => undo.mutate(item.id)}
            >
              Undo
            </Button>
          </li>
        ))}
      </ul>
      {undo.isError && (
        <p role="alert" className="text-sm text-danger">
          {undo.error.message}
        </p>
      )}
    </section>
  )
}
