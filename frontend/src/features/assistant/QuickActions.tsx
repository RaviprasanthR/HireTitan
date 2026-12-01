import { Briefcase, ClipboardCheck, Link2, Loader2, Mail, MessageSquareText } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useState } from 'react'
import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { useJobChoices, useQuickActions, type QuickAction } from './api'
import type { QuickStatus } from './changes'
import { chip, MikasaSays } from './MikasaSays'

const field =
  'w-full rounded-lg border border-slate bg-background px-2 py-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-primary/60'

const ICONS: Record<string, LucideIcon> = {
  linkedin_request: Link2,
  linkedin_message: MessageSquareText,
  email: Mail,
  update_status: ClipboardCheck,
  add_job: Briefcase,
}

const STATUSES: { value: QuickStatus; label: string }[] = [
  { value: 'applied', label: 'Applied' },
  { value: 'inquired', label: 'Inquired' },
  { value: 'not_applied', label: 'Not applied (take back)' },
  { value: 'not_inquired', label: 'Not inquired (take back)' },
]

function problemText(error: unknown): string {
  if (error instanceof ApiError) return error.detail
  return error instanceof Error ? error.message : 'That did not work.'
}

/**
 * The chat's first way in (FR-029, amended 2026-11-24): five quick actions, each with a small
 * form. They run HireTitan's own actions; nothing here calls the AI. Shown as Mikasa's message in
 * the chat, and hidden while the person types (Ravi, 2026-11-28).
 */
export function QuickActions({
  onPick,
  onTypeInstead,
}: {
  onPick: (action: QuickAction) => void
  onTypeInstead: () => void
}) {
  const actions = useQuickActions()
  return (
    <MikasaSays label="Quick actions">
      <p className="mb-1.5">What would you like to do?</p>
      <ul className="flex flex-wrap gap-1.5">
        {actions.data?.map((action, index) => {
          const Icon = ICONS[action.key] ?? Briefcase
          return (
            <li
              key={action.key}
              className="mikasa-rise"
              style={{ animationDelay: `${index * 40}ms` }}
            >
              <button
                type="button"
                onClick={() => onPick(action)}
                className={chip}
              >
                <Icon aria-hidden className="size-3.5 text-link" />
                {action.label}
              </button>
            </li>
          )
        })}
      </ul>
      <Button
        type="button"
        variant="link"
        size="xs"
        className="mt-1 h-auto px-0 text-sm text-link"
        onClick={onTypeInstead}
      >
        Ask something else
      </Button>
    </MikasaSays>
  )
}

/** A job to act on, picked from the person's own jobs. */
function JobPick({ value, onChange }: { value: string; onChange: (job: string) => void }) {
  const jobs = useJobChoices(true)
  return (
    <label className="text-xs">
      Job
      <select
        className={field}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={jobs.isPending}
      >
        <option value="">{jobs.isPending ? 'Loading your jobs…' : 'Choose a job'}</option>
        {jobs.data?.map((job) => (
          <option key={job.id} value={`job:${job.id}`}>
            {job.title} at {job.company_name}
          </option>
        ))}
      </select>
    </label>
  )
}

function FormFrame({
  title,
  onBack,
  onSubmit,
  busy,
  problem,
  submit,
  disabled,
  children,
}: {
  title: string
  onBack: () => void
  onSubmit: () => void
  busy: boolean
  problem: string | null
  submit: string
  disabled: boolean
  children: React.ReactNode
}) {
  return (
    <form
      aria-label={title}
      className="mikasa-rise flex flex-col gap-2 border-t border-hairline p-3 text-sm"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit()
      }}
    >
      <p className="font-medium">{title}</p>
      {children}
      {problem && (
        <p role="alert" className="text-xs text-danger">
          {problem}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={busy || disabled}>
          {busy && <Loader2 aria-hidden className="animate-spin" />}
          {submit}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onBack}>
          Back
        </Button>
      </div>
    </form>
  )
}

/** Update a job's status: pick the job and the status; small and undoable, so it applies at once. */
export function StatusForm({
  onBack,
  onRun,
}: {
  onBack: () => void
  onRun: (job: string, status: QuickStatus) => Promise<void>
}) {
  const [job, setJob] = useState('')
  const [status, setStatus] = useState<QuickStatus>('applied')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  return (
    <FormFrame
      title="Update a job's status"
      onBack={onBack}
      busy={busy}
      problem={problem}
      submit="Update"
      disabled={!job}
      onSubmit={() => {
        setBusy(true)
        setProblem(null)
        onRun(job, status)
          .then(onBack)
          .catch((error: unknown) => setProblem(problemText(error)))
          .finally(() => setBusy(false))
      }}
    >
      <JobPick value={job} onChange={setJob} />
      <label className="text-xs">
        Status
        <select
          className={field}
          value={status}
          onChange={(event) => setStatus(event.target.value as QuickStatus)}
        >
          {STATUSES.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
    </FormFrame>
  )
}
