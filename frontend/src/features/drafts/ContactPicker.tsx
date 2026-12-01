import { useState } from 'react'
import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { type SentInput, useRecipients } from './api'

const input = 'rounded-md border border-muted-foreground bg-background px-3 py-1.5 text-sm'

/** Whom a LinkedIn message or connection request went to (004 FR-024): one of the company's
 * contacts, or someone new (name, and optionally role and profile link). A company that is not on
 * the person's list is added only after they agree. */
export function ContactPicker({
  jobId,
  pending,
  error,
  onPick,
}: {
  jobId: string
  pending: boolean
  error: Error | null
  onPick: (choice: SentInput) => void
}) {
  const recipients = useRecipients(jobId)
  const [typing, setTyping] = useState(false)
  const [name, setName] = useState('')
  const [role, setRole] = useState('')
  const [link, setLink] = useState('')
  const contacts = recipients.data?.contacts ?? []
  const needsCompany = error instanceof ApiError && error.problem?.reason === 'company_not_listed'
  const newContact = () => ({
    new_contact: { name, ...(role ? { role } : {}), ...(link ? { linkedin_url: link } : {}) },
  })

  return (
    <div role="group" aria-label="Who did it go to?" className="space-y-2 text-sm">
      <p>Who did it go to?</p>
      <div className="flex flex-wrap gap-2">
        {contacts.map((c) => (
          <Button
            key={c.contact_id}
            type="button"
            size="sm"
            variant="outline"
            disabled={pending}
            onClick={() => onPick({ contact_id: c.contact_id })}
          >
            {c.name}
            {c.role ? `, ${c.role}` : ''}
          </Button>
        ))}
        <Button type="button" size="sm" variant="ghost" onClick={() => setTyping(true)}>
          Someone else
        </Button>
      </div>
      {typing && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1">
            Name
            <input className={input} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1">
            Role (optional)
            <input className={input} value={role} onChange={(e) => setRole(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1">
            LinkedIn profile (optional)
            <input className={input} value={link} onChange={(e) => setLink(e.target.value)} />
          </label>
          <Button
            type="button"
            size="sm"
            disabled={pending || name.trim() === ''}
            onClick={() => onPick(newContact())}
          >
            Record it
          </Button>
        </div>
      )}
      {needsCompany && (
        <p className="flex flex-wrap items-center gap-2">
          <span>{error.message}</span>
          <Button
            type="button"
            size="sm"
            disabled={pending}
            onClick={() => onPick({ ...newContact(), add_company: true })}
          >
            Yes, add the company
          </Button>
        </p>
      )}
    </div>
  )
}
