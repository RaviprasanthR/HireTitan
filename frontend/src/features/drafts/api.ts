import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from '@/api/client'
import type { components } from '@/api/schema'

export type Draft = components['schemas']['DraftOut']
export type DraftsOut = components['schemas']['DraftsOut']
export type Recipients = components['schemas']['RecipientsOut']
export type DraftKind = Draft['kind']
export type RecipientKind = Recipients['kinds'][number]

export const KIND_LABEL: Record<RecipientKind, string> = {
  recruiter: 'Recruiter',
  hiring_manager: 'Hiring manager',
  engineer: 'Engineer',
  other: 'Other',
}

export type RecipientChoice = { contact_id: string } | { name: string; role?: string }

export type Outreach = components['schemas']['OutreachOut']

/** What the person recorded sending for a job (004 FR-025); refreshed with the drafts. */
export function useOutreach(jobId: string) {
  return useQuery({
    queryKey: ['drafts', jobId, 'outreach'],
    queryFn: () => apiFetch<{ items: Outreach[] }>(`/jobs/${jobId}/outreach`),
  })
}

export function useUndoOutreach(jobId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (recordId: string) => apiFetch(`/outreach/${recordId}/undo`, { method: 'POST' }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['drafts', jobId] })
      void client.invalidateQueries({ queryKey: ['jobs'] })
    },
  })
}

export function useRecipients(jobId: string) {
  return useQuery({
    queryKey: ['drafts', jobId, 'recipients'],
    queryFn: () => apiFetch<Recipients>(`/jobs/${jobId}/recipients`),
  })
}

/** The job's drafts; refetched every 3 s while one is being written (the event stream also does). */
export function useDrafts(jobId: string) {
  return useQuery({
    queryKey: ['drafts', jobId, 'list'],
    queryFn: () => apiFetch<DraftsOut>(`/jobs/${jobId}/drafts`),
    refetchInterval: (query) =>
      query.state.data?.drafts.some((draft) => draft.status === 'writing') ? 3000 : false,
  })
}

export function useCreateDraft(jobId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { kind: DraftKind; recipient: RecipientChoice; regenerate: boolean }) =>
      apiFetch(`/jobs/${jobId}/drafts`, { method: 'POST', json: input }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['drafts', jobId, 'list'] }),
  })
}

export function useEditDraft(jobId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, text }: { id: string; text: string }) =>
      apiFetch<Draft>(`/drafts/${id}`, { method: 'PUT', json: { text } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['drafts', jobId, 'list'] }),
  })
}

export function useRemoveDraft(jobId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => apiFetch(`/drafts/${id}`, { method: 'DELETE' }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['drafts', jobId, 'list'] }),
  })
}

export type SentInput = {
  purpose?: 'application' | 'question'
  contact_id?: string
  new_contact?: { name: string; role?: string; linkedin_url?: string }
  add_company?: boolean
}

/** The person sent a draft themselves; HireTitan only records it (004 FR-021, FR-026). */
export function useMarkSent(jobId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...body }: SentInput & { id: string }) =>
      apiFetch(`/drafts/${id}/sent`, { method: 'POST', json: body }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['drafts', jobId] })
      void client.invalidateQueries({ queryKey: ['jobs'] })
    },
  })
}

/** "Not yet" on the "Did you send it?" card: never asked again (004 FR-020). */
export function useDismissSent(jobId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => apiFetch(`/drafts/${id}/sent/ask-dismissed`, { method: 'POST' }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['drafts', jobId, 'list'] }),
  })
}
