import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from '@/api/client'
import type { components } from '@/api/schema'

export type Connection = components['schemas']['ConnectionOut']
export type RecordConnection = Partial<components['schemas']['RecordIn']>

export const STATUS_LABEL: Record<Connection['status'], string> = {
  pending: 'Pending',
  accepted: 'Accepted',
  messaged: 'Messaged',
  gave_up: 'Gave up',
}

/** The job's recorded connection requests (005 FR-019). HireTitan never sends any. */
export function useJobConnections(jobId: string) {
  return useQuery({
    queryKey: ['connections', 'job', jobId],
    queryFn: () => apiFetch<Connection[]>(`/jobs/${jobId}/connections`),
  })
}

/** Every recorded request across jobs, newest first, for the Connections tab (005 FR-018). */
export function useAllConnections(status: Connection['status'] | '') {
  return useQuery({
    queryKey: ['connections', 'all', status],
    queryFn: () => apiFetch<Connection[]>(status ? `/connections?status=${status}` : '/connections'),
  })
}

/** What Mikasa is asked, in the person's words: only a draft comes back, never a sent message. */
export function messageRequest(c: Connection): string {
  return `Write a LinkedIn message to ${c.contact_name} for ${c.job.title} at ${c.job.company}. They accepted my connection request.`
}

function useRefresh(jobId: string) {
  const client = useQueryClient()
  return () => {
    void client.invalidateQueries({ queryKey: ['connections'] })
    void client.invalidateQueries({ queryKey: ['drafts', jobId] })
    void client.invalidateQueries({ queryKey: ['jobs'] })
  }
}

export function useRecordConnection(jobId: string) {
  const refresh = useRefresh(jobId)
  return useMutation({
    mutationFn: (body: RecordConnection) =>
      apiFetch(`/jobs/${jobId}/connections`, { method: 'POST', json: body }),
    onSuccess: refresh,
  })
}

/** Undo of the recording itself: 004's outreach undo, which removes the request (FR-006). */
export function useUndoRecording(jobId: string) {
  const refresh = useRefresh(jobId)
  return useMutation({
    mutationFn: (recordId: string) => apiFetch(`/outreach/${recordId}/undo`, { method: 'POST' }),
    onSuccess: refresh,
  })
}

/** Accepted or Gave up by hand, and Undo of that change (005 FR-006, FR-009). */
export function useConnectionChange(jobId: string) {
  const refresh = useRefresh(jobId)
  return useMutation({
    mutationFn: ({ id, path, json }: { id: string; path: 'status' | 'undo'; json?: unknown }) =>
      apiFetch(`/connections/${id}/${path}`, { method: 'POST', json }),
    onSuccess: refresh,
  })
}
