import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { ApiError, apiFetch } from '@/api/client'
import { Button } from '@/components/ui/button'

type Candidate = { id: string; title: string }
type Reading = {
  id: string
  platform: string
  company: string | null
  title: string | null
  change: string
  job_id: string | null
  candidates: Candidate[]
  undo_until: string
  undone: boolean
}

const URL = '/mail/applications'
const CHANGE: Record<string, string> = {
  created: 'Added to In pipeline',
  moved: 'Moved to In pipeline',
  matched: 'Already in In pipeline',
  left_for_person: 'Which job was it?',
}

function problem(error: unknown): string {
  return error instanceof ApiError ? error.message : 'That did not work. Please try again.'
}

/** "N applications added from email" on Home (004 FR-016a): opens the list of what the mail
 * check changed, each with Undo for 7 days; two possible jobs are left for the person. */
export function ApplicationsNotice() {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const notice = useQuery({
    queryKey: ['applications-notice'],
    queryFn: () => apiFetch<{ count?: number }>(`${URL}/notice`),
    refetchOnWindowFocus: false,
  })
  const list = useQuery({
    queryKey: ['applications'],
    queryFn: () => apiFetch<{ items: Reading[] }>(URL),
    enabled: open,
  })
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ['applications'] })
    void client.invalidateQueries({ queryKey: ['applications-notice'] })
    void client.invalidateQueries({ queryKey: ['jobs'] })
  }
  const act = useMutation({
    mutationFn: ({ path, json }: { path: string; json?: unknown }) =>
      apiFetch(`${URL}/${path}`, { method: 'POST', json }),
    onSuccess: () => {
      setError(null)
      refresh()
    },
    onError: (e) => setError(problem(e)),
  })

  const count = notice.data?.count ?? 0
  if (!open && count === 0) return null

  const openList = () => {
    setOpen(true)
    // best effort: if it fails, the notice simply shows again next time
    void apiFetch(`${URL}/seen`, { method: 'POST' })
      .then(() => client.invalidateQueries({ queryKey: ['applications-notice'] }))
      .catch(() => undefined)
  }

  if (!open) {
    return (
      <p className="rounded-lg bg-surface px-4 py-2 text-sm">
        <button type="button" className="font-medium text-link underline" onClick={openList}>
          {count === 1 ? '1 application added from email' : `${count} applications added from email`}
        </button>
      </p>
    )
  }

  const items = list.data?.items ?? []
  return (
    <section aria-label="Applications from email" className="rounded-lg bg-surface px-4 py-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-semibold">Applications from email</h2>
        <Button type="button" size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Close
        </Button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-danger">
          {error}
        </p>
      )}
      {list.isPending && <p className="mt-2 text-muted-foreground">Loading…</p>}
      {list.isError && (
        <p role="alert" className="mt-2 text-danger">
          {problem(list.error)}
        </p>
      )}
      <ul className="mt-2 space-y-2">
        {items.map((r) => {
          const name = `${r.title ?? 'A role'} at ${r.company ?? 'a company'}`
          const canUndo =
            (r.change === 'created' || r.change === 'moved') &&
            !r.undone &&
            new Date(r.undo_until) > new Date()
          return (
            <li key={r.id} className="flex flex-wrap items-center gap-2">
              <span>
                {name}: {r.undone ? 'Undone' : (CHANGE[r.change] ?? r.change)}
              </span>
              {canUndo && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => act.mutate({ path: `${r.id}/undo` })}
                >
                  Undo
                </Button>
              )}
              {r.change === 'left_for_person' && (
                <span className="flex flex-wrap gap-1">
                  {r.candidates.map((c) => (
                    <Button
                      key={c.id}
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => act.mutate({ path: `${r.id}/resolve`, json: { job_id: c.id } })}
                    >
                      {c.title}
                    </Button>
                  ))}
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      act.mutate({ path: `${r.id}/resolve`, json: { add_as_new: true } })
                    }
                  >
                    Add as a new job
                  </Button>
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
