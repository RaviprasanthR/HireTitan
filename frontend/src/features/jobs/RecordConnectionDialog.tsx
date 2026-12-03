import { useState } from 'react'
import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { useRecipients } from '@/features/drafts/api'
import { type RecordConnection, useRecordConnection } from './connectionsApi'

const INPUT = 'w-full rounded-md border border-muted-foreground bg-background px-3 py-1.5 text-sm'

/** Records a LinkedIn connection request the person sent themselves (005 US1). Nothing is sent. */
export function RecordConnectionDialog({
  jobId,
  today,
  onDone,
  onCancel,
}: {
  jobId: string
  today: string
  onDone: () => void
  onCancel: () => void
}) {
  const recipients = useRecipients(jobId)
  const save = useRecordConnection(jobId)
  const [who, setWho] = useState<'contact' | 'new'>('contact')
  const [contact, setContact] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState('')
  const [link, setLink] = useState('')
  const [sentOn, setSentOn] = useState(today)
  const contacts = recipients.data?.contacts ?? []

  const send = (extra: Partial<RecordConnection> = {}) => {
    const base: RecordConnection =
      who === 'contact'
        ? { contact_ref: `contact:${contact}` }
        : {
            new_contact: {
              name: name.trim(),
              ...(role.trim() && { role: role.trim() }),
              ...(link.trim() && { linkedin_url: link.trim() }),
            },
          }
    const body = { ...base, sent_on: sentOn, ...extra }
    if (extra.contact_ref) delete body.new_contact
    save.mutate(body, { onSuccess: onDone })
  }

  const problem = save.error instanceof ApiError ? save.error.problem : null
  const reason = problem?.reason
  const ready = who === 'contact' ? Boolean(contact) : Boolean(name.trim())

  return (
    <form
      aria-label="Record a connection request"
      className="space-y-3 rounded-lg bg-surface p-4"
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
    >
      <p className="font-medium">Record a connection request</p>
      <p className="text-sm text-muted-small">
        You sent it on LinkedIn yourself; HireTitan only keeps track of it.
      </p>
      <fieldset className="flex gap-4 text-sm">
        <legend className="sr-only">Who did you send it to?</legend>
        <label className="flex items-center gap-1">
          <input
            type="radio"
            name="who"
            checked={who === 'contact'}
            onChange={() => setWho('contact')}
          />
          A contact
        </label>
        <label className="flex items-center gap-1">
          <input type="radio" name="who" checked={who === 'new'} onChange={() => setWho('new')} />
          Someone new
        </label>
      </fieldset>
      {who === 'contact' ? (
        <label className="block space-y-1 text-sm">
          <span>Contact</span>
          <select className={INPUT} value={contact} onChange={(e) => setContact(e.target.value)}>
            <option value="">Pick a contact</option>
            {contacts.map((c) => (
              <option key={c.contact_id} value={c.contact_id}>
                {c.role ? `${c.name} (${c.role})` : c.name}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <div className="space-y-2">
          <label className="block space-y-1 text-sm">
            <span>Name</span>
            <input className={INPUT} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="block space-y-1 text-sm">
            <span>Role (optional)</span>
            <input className={INPUT} value={role} onChange={(e) => setRole(e.target.value)} />
          </label>
          <label className="block space-y-1 text-sm">
            <span>LinkedIn profile link (optional)</span>
            <input className={INPUT} value={link} onChange={(e) => setLink(e.target.value)} />
          </label>
        </div>
      )}
      <label className="block space-y-1 text-sm">
        <span>Sent on</span>
        <input
          type="date"
          className={INPUT}
          max={today}
          value={sentOn}
          onChange={(e) => setSentOn(e.target.value)}
        />
      </label>
      {save.isError && (
        <div role="alert" className="space-y-2 text-sm text-danger">
          <p>{save.error.message}</p>
          {reason === 'company_not_listed' && (
            <Button type="button" size="sm" onClick={() => send({ add_company: true })}>
              Add the company and record
            </Button>
          )}
          {reason === 'same_name_contact' && typeof problem?.contact_ref === 'string' && (
            <Button
              type="button"
              size="sm"
              onClick={() => send({ contact_ref: problem.contact_ref as string })}
            >
              Use that contact
            </Button>
          )}
        </div>
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={!ready || !sentOn || save.isPending}>
          Record
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
