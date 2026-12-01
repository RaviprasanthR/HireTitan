import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { type Draft, type SentInput, useDismissSent, useMarkSent } from './api'
import { ContactPicker } from './ContactPicker'

const CHANNEL: Record<Draft['kind'], string> = {
  email: 'email',
  referral_message: 'LinkedIn message',
  connection_request: 'connection request',
}
// a draft written in the last few minutes has not been sent yet: ask only when the person comes back
const ASK_AFTER_MS = 10 * 60 * 1000

/** Under a draft: "Mark as sent", or when it was. HireTitan never sends anything; this records
 * that the person did (004 FR-020..FR-026). An email asks whether it was an application. */
export function SentControl({ jobId, draft }: { jobId: string; draft: Draft }) {
  const mark = useMarkSent(jobId)
  const dismiss = useDismissSent(jobId)
  const [choosing, setChoosing] = useState(false)
  const [openedAt] = useState(() => Date.now()) // when the person came to this page
  if (draft.sent_on) {
    return <p className="text-sm text-muted-small">You sent this on {draft.sent_on}.</p>
  }
  const send = (purpose?: 'application' | 'question') =>
    mark.mutate({ id: draft.id, ...(purpose ? { purpose } : {}) })
  const asking =
    draft.ask_sent && openedAt - new Date(draft.updated_at).getTime() > ASK_AFTER_MS
  const pick = () => setChoosing(true)
  const record = (choice: SentInput) => mark.mutate({ id: draft.id, ...choice })
  return (
    <div className="space-y-2 text-sm">
      {asking && !choosing && (
        <div role="group" aria-label="Did you send it?" className="flex flex-wrap items-center gap-2">
          <span>
            Did you send the {CHANNEL[draft.kind]} to {draft.recipient.name}?
          </span>
          <Button type="button" size="sm" onClick={pick}>
            Yes, record it
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => dismiss.mutate(draft.id)}>
            Not yet
          </Button>
        </div>
      )}
      {!asking && !choosing && (
        <Button type="button" size="sm" variant="outline" disabled={mark.isPending} onClick={pick}>
          Mark as sent
        </Button>
      )}
      {choosing && draft.kind !== 'email' && (
        <ContactPicker jobId={jobId} pending={mark.isPending} error={mark.error} onPick={record} />
      )}
      {choosing && draft.kind === 'email' && (
        <div role="group" aria-label="What was the email?" className="flex flex-wrap items-center gap-2">
          <span>Was it an application or a question?</span>
          <Button type="button" size="sm" onClick={() => send('application')}>
            An application
          </Button>
          <Button type="button" size="sm" variant="outline" onClick={() => send('question')}>
            A question
          </Button>
        </div>
      )}
      {mark.error && draft.kind === 'email' && (
        <p role="alert" className="text-danger">
          {mark.error.message}
        </p>
      )}
    </div>
  )
}
