import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { ApiError, apiFetch } from '@/api/client'
import type { components } from '@/api/schema'
import { Button } from '@/components/ui/button'
import type { SentInput } from '@/features/drafts/api'
import { MikasaSays, PersonSays } from './MikasaSays'

type ToAsk = components['schemas']['ToAskOut']

const WHAT: Record<string, string> = {
  email: 'the email',
  referral_message: 'the LinkedIn message',
  connection_request: 'the connection request',
}

type Answered = { item: ToAsk; said: string; reply: string }

function useToAsk() {
  return useQuery({
    queryKey: ['drafts', 'to-ask'],
    queryFn: () => apiFetch<{ items: ToAsk[] }>('/outreach/to-ask'),
  })
}

function question(item: ToAsk): string {
  const to = item.recipient_name ? ` to ${item.recipient_name}` : ''
  const what = WHAT[item.kind] ?? 'the draft'
  return `Did you send ${what}${to} for ${item.job_title} at ${item.company_name}?`
}

/** In a new conversation, Mikasa asks once about drafts the person may have sent (004 FR-020),
 * one at a time, as her own messages with only Yes and Not yet (Ravi, 2026-11-28). */
export function SentQuestions({ onAsking }: { onAsking: (asking: boolean) => void }) {
  const client = useQueryClient()
  const toAsk = useToAsk()
  const [answered, setAnswered] = useState<Answered[]>([])
  const [problem, setProblem] = useState<string | null>(null)
  const done = new Set(answered.map((a) => a.item.draft_id))
  const item = (toAsk.data?.items ?? []).find((i) => !done.has(i.draft_id))
  const asking = item !== undefined
  // while a question waits, the chat offers only its answers (Ravi, 2026-11-28)
  useEffect(() => {
    onAsking(asking)
    return () => onAsking(false) // unmounted mid-question: give the panel its controls back
  }, [asking, onAsking])

  const answer = useMutation({
    mutationFn: ({ draft, body }: { draft: ToAsk; body: SentInput | null; said: string }) =>
      body === null
        ? apiFetch(`/drafts/${draft.draft_id}/sent/ask-dismissed`, { method: 'POST' })
        : apiFetch(`/drafts/${draft.draft_id}/sent`, { method: 'POST', json: body }),
    onSuccess: (_, { draft, body, said }) => {
      const reply = body === null ? "OK, I won't ask again." : 'Noted. You can undo it on the job.'
      setAnswered((was) => [...was, { item: draft, said, reply }])
      setProblem(null)
      void client.invalidateQueries({ queryKey: ['drafts'] })
      if (body !== null) void client.invalidateQueries({ queryKey: ['jobs'] })
    },
    onError: (error) => setProblem(error instanceof ApiError ? error.detail : 'That did not work.'),
  })

  function yes(draft: ToAsk) {
    // an email's yes is the application (Ravi, 2026-11-29); a question can be marked on the job
    const body: SentInput = {
      ...(draft.kind === 'email' ? { purpose: 'application' as const } : {}),
      ...(draft.recipient_contact_id ? { contact_id: draft.recipient_contact_id } : {}),
    }
    answer.mutate({ draft, body, said: 'Yes' })
  }

  return (
    <>
      {answered.map(({ item: was, said, reply }) => (
        <div key={was.draft_id} className="contents">
          <MikasaSays>{question(was)}</MikasaSays>
          <PersonSays>{said}</PersonSays>
          <MikasaSays>{reply}</MikasaSays>
        </div>
      ))}
      {item && (
        <MikasaSays label="Did you send it?">
          <p>{question(item)}</p>
          <div className="mt-2 flex gap-2">
            <Button type="button" size="sm" disabled={answer.isPending} onClick={() => yes(item)}>
              Yes
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={answer.isPending}
              onClick={() => answer.mutate({ draft: item, body: null, said: 'Not yet' })}
            >
              Not yet
            </Button>
          </div>
          {problem && (
            <p role="alert" className="mt-1 text-xs text-danger">
              {problem}
            </p>
          )}
        </MikasaSays>
      )}
    </>
  )
}
