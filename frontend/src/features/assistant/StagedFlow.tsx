import { Loader2 } from 'lucide-react'
import { useState } from 'react'
import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { type DraftKindName, type Staged, useRefCard } from './api'
import { chip, MikasaSays } from './MikasaSays'
import { RefCard } from './RefCard'

const field =
  'w-full rounded-lg border border-slate bg-background px-2 py-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-primary/60'

const KINDS: { kind: DraftKindName; label: string }[] = [
  { kind: 'connection_request', label: 'LinkedIn connection message' },
  { kind: 'referral_message', label: 'LinkedIn message' },
  { kind: 'email', label: 'Email' },
]

function problemText(error: unknown): string {
  if (error instanceof ApiError) return error.detail
  return error instanceof Error ? error.message : 'That did not work.'
}

/**
 * The chat's post-to-draft flow (Ravi, 2026-11-24): paste a job post or link, say what to write,
 * get the draft, and only then answer whether to save the job. Nothing is saved before the yes.
 * The `chat` part holds Mikasa's choices, shown in the conversation; the `box` part holds the
 * fields the person types into, shown where the text box is (Ravi, 2026-11-28). Under the draft:
 * Edit, Write another and Looks good; only then save or discard, and after a save, "Did you send
 * it?" with Yes and Not yet (an email's yes is the application).
 */
export function StagedFlow({
  part,
  view,
  onPost,
  onDetails,
  onChoose,
  onSave,
  onDiscard,
  onAgain,
  onEdit,
  onSent,
}: {
  part: 'chat' | 'box'
  view: Staged
  onPost: (text: string) => Promise<void>
  onDetails: (title: string, company: string) => Promise<void>
  onChoose: (kind: DraftKindName) => Promise<void>
  onSave: () => Promise<void>
  onDiscard: () => Promise<void>
  onAgain: (draftRef: string) => Promise<void>
  onEdit: (draftRef: string, text: string) => Promise<void>
  onSent: (sent: boolean, purpose?: 'application' | 'question') => Promise<void>
}) {
  const [text, setText] = useState('')
  const [reviewed, setReviewed] = useState(false) // "Looks good": the draft is what they want
  const [editing, setEditing] = useState<string | null>(null) // the draft text being edited
  // the draft's text, as its card above loads it; Edit waits for it, so an empty box can never
  // be saved over the real draft
  const card = useRefCard(view.draft_ref ?? '')
  const draftReady =
    card.isSuccess && (card.data.lines ?? []).length > 0 && !card.data.subtitle?.includes('writing')
  const draftText = () => (card.data?.lines ?? []).join('\n\n')
  // what the post did name fills the form; only the rest is typed (Ravi, 2026-11-29)
  const [title, setTitle] = useState(view.title ?? '')
  const [company, setCompany] = useState(view.company ?? '')
  const [heldRef, setHeldRef] = useState(view.job_ref)
  if (heldRef !== view.job_ref) {
    setHeldRef(view.job_ref)
    setTitle(view.title ?? '')
    setCompany(view.company ?? '')
  }
  const [busy, setBusy] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  async function run(name: string, step: () => Promise<void>) {
    setBusy(name)
    setProblem(null)
    try {
      await step()
    } catch (error) {
      setProblem(problemText(error))
    } finally {
      setBusy(null)
    }
  }

  const spinner = (name: string) =>
    busy === name && <Loader2 aria-hidden className="animate-spin" />

  return (
    <section
      aria-label={part === 'box' ? 'Job post' : 'Job post choices'}
      className={
        part === 'box'
          ? 'flex flex-col gap-2 border-t border-hairline p-3 text-sm empty:hidden'
          : 'flex flex-col gap-2 text-sm empty:hidden'
      }
    >
      {part === 'box' && view.step === 'need_post' && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            void run('post', async () => {
              await onPost(text)
              setText('')
            })
          }}
        >
          <label className="text-xs">
            Job post or link
            <textarea
              className={`${field} min-h-24`}
              value={text}
              maxLength={40000}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                // Enter sends; Shift+Enter is a new line
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }}
              placeholder="https://… or the whole posting (Enter to continue, Shift+Enter for a new line)"
            />
          </label>
          <p className="text-xs text-muted-small">
            The post is kept only for this draft until you say it can be saved. HireTitan reads its
            title and company; nothing is sent anywhere.
          </p>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={busy !== null || text.trim() === ''}>
              {spinner('post')}
              Continue
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy !== null}
              onClick={() => void run('discard', onDiscard)}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      {part === 'box' && view.step === 'need_details' && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            void run('details', () => onDetails(title, company))
          }}
        >
          <div className="flex gap-2">
            <label className="flex-1 text-xs">
              Job title
              <input
                className={field}
                value={title}
                maxLength={200}
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label className="flex-1 text-xs">
              Company
              <input
                className={field}
                value={company}
                maxLength={120}
                onChange={(event) => setCompany(event.target.value)}
              />
            </label>
          </div>
          <div className="flex gap-2">
            <Button
              type="submit"
              size="sm"
              disabled={busy !== null || title.trim() === '' || company.trim() === ''}
            >
              {spinner('details')}
              Continue
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy !== null}
              onClick={() => void run('discard', onDiscard)}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      {part === 'chat' && view.step === 'need_kind' && (
        <MikasaSays label="What to write">
          <ul className="flex flex-wrap gap-1.5">
            {KINDS.map(({ kind, label }) => (
              <li key={kind}>
                <button
                  type="button"
                  disabled={busy !== null}
                  onClick={() => void run(kind, () => onChoose(kind))}
                  className={chip}
                >
                  {spinner(kind)}
                  {label}
                </button>
              </li>
            ))}
          </ul>
          <Button
            type="button"
            size="xs"
            variant="ghost"
            className="mt-1 px-0"
            disabled={busy !== null}
            onClick={() => void run('discard', onDiscard)}
          >
            Never mind
          </Button>
        </MikasaSays>
      )}

      {part === 'chat' &&
        (view.step === 'drafting' || view.step === 'ask_save' || view.step === 'ask_sent') &&
        view.draft_ref && <RefCard refText={view.draft_ref} />}

      {part === 'chat' &&
        view.draft_ref &&
        (view.step === 'ask_save' || view.step === 'ask_sent') &&
        !reviewed &&
        (editing === null ? (
          <MikasaSays label="Your draft">
            <p>Here is your draft. Change it, or shall I write another?</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <button
                type="button"
                className={chip}
                disabled={busy !== null || !draftReady}
                onClick={() => setEditing(draftText())}
              >
                Edit
              </button>
              <button
                type="button"
                className={chip}
                disabled={busy !== null}
                onClick={() => void run('again', () => onAgain(view.draft_ref as string))}
              >
                {spinner('again')}
                Write another
              </button>
              <button
                type="button"
                className={chip}
                disabled={busy !== null}
                onClick={() => setReviewed(true)}
              >
                Looks good
              </button>
            </div>
          </MikasaSays>
        ) : (
          <form
            aria-label="Edit the draft"
            className="flex flex-col gap-2"
            onSubmit={(event) => {
              event.preventDefault()
              void run('edit', async () => {
                await onEdit(view.draft_ref as string, editing)
                setEditing(null)
              })
            }}
          >
            <label className="text-xs">
              Your draft
              <textarea
                className={`${field} min-h-48`}
                value={editing}
                maxLength={2000}
                onChange={(event) => setEditing(event.target.value)}
              />
            </label>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={busy !== null || !editing.trim()}>
                {spinner('edit')}
                Save changes
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(null)}>
                Cancel
              </Button>
            </div>
          </form>
        ))}

      {part === 'chat' && view.step === 'ask_save' && (reviewed || !view.draft_ref) && (
        <MikasaSays>
          <p>
            Would you like me to save <strong>{view.label}</strong> to your jobs?
          </p>
          <p className="text-xs text-muted-small">
            If not, the job and this draft are both discarded, so copy the draft first.
          </p>
          <div className="mt-2 flex gap-2">
            <Button
              type="button"
              size="sm"
              disabled={busy !== null}
              onClick={() => void run('save', onSave)}
            >
              {spinner('save')}
              Yes, save it
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy !== null}
              onClick={() => void run('discard', onDiscard)}
            >
              {spinner('discard')}
              No, discard
            </Button>
          </div>
        </MikasaSays>
      )}

      {part === 'chat' && view.step === 'ask_sent' && reviewed && (
        <MikasaSays label="Did you send it?">
          <p>Did you send it?</p>
          <div className="mt-2 flex gap-2">
            <Button
              type="button"
              size="sm"
              disabled={busy !== null}
              // an email's yes is the application (Ravi, 2026-11-29)
              onClick={() =>
                void run('sent', () =>
                  onSent(true, view.kind === 'email' ? 'application' : undefined),
                )
              }
            >
              Yes
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy !== null}
              onClick={() => void run('sent', () => onSent(false))}
            >
              Not yet
            </Button>
          </div>
        </MikasaSays>
      )}

      {problem && (
        <p role="alert" className="text-xs text-danger">
          {problem}
        </p>
      )}
    </section>
  )
}
