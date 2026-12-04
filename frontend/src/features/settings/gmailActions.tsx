import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertDialog } from 'radix-ui'
import { useState } from 'react'
import { ApiError, apiFetch } from '@/api/client'
import { Button } from '@/components/ui/button'

export type MailRole = 'job_search' | 'linkedin'

export const GMAIL_GUIDE = 'https://github.com/RaviprasanthR/HireTitan/blob/master/docs/gmail-setup.md'
export const CONNECTION_KEY = ['mail', 'connection'] as const


export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.detail : 'Something went wrong. Please try again.'
}


const WORDS: Record<MailRole, { title: string; text: string; confirm: string }> = {
  job_search: {
    title: 'Disconnect Gmail?',
    text: 'HireTitan hands its access back to Google and forgets which emails it has read. Jobs it already found stay in Explore.',
    confirm: 'Disconnect Gmail',
  },
  linkedin: {
    title: 'Disconnect the LinkedIn account?',
    text: 'HireTitan hands this account’s access back to Google. LinkedIn mail is read from the job-search account again. Jobs and connection requests it already found stay.',
    confirm: 'Disconnect LinkedIn account',
  },
}

/** The path of a mail endpoint for one account: the job-search account has none, as before. */
const forRole = (path: string, role: MailRole) => (role === 'linkedin' ? `${path}?role=linkedin` : path)

export function Disconnect({
  onDone,
  role = 'job_search',
}: {
  onDone: (revoked: boolean) => void
  role?: MailRole
}) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const disconnect = useMutation({
    mutationFn: () => apiFetch<{ revoked: boolean }>(forRole('/mail/connection', role), { method: 'DELETE' }),
    onSuccess: async (result) => {
      onDone(result?.revoked !== false)
      setOpen(false)
      await queryClient.invalidateQueries({ queryKey: CONNECTION_KEY })
    },
    onError: (e) => setError(messageOf(e)),
  })

  return (
    <AlertDialog.Root
      open={open}
      onOpenChange={(next) => {
        setOpen(next)
        setError(null)
      }}
    >
      <AlertDialog.Trigger asChild>
        <Button type="button" variant="outline">
          Disconnect
        </Button>
      </AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 bg-black/60" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 w-full max-w-lg -translate-x-1/2 -translate-y-1/2 space-y-4 rounded-lg bg-surface p-6">
          <AlertDialog.Title className="text-lg font-semibold">{WORDS[role].title}</AlertDialog.Title>
          <AlertDialog.Description className="text-sm text-muted-small">
            {WORDS[role].text}
          </AlertDialog.Description>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <div className="flex gap-3">
            <Button
              type="button"
              variant="danger"
              disabled={disconnect.isPending}
              onClick={(event) => {
                event.preventDefault() // stay open until the server answers
                disconnect.mutate()
              }}
            >
              {WORDS[role].confirm}
            </Button>
            <AlertDialog.Cancel asChild>
              <Button type="button" variant="cancel">
                Cancel
              </Button>
            </AlertDialog.Cancel>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}

const LOOPBACK = new Set(['localhost', '127.0.0.1', '[::1]'])

function safeSignInAddress(url: URL): boolean {
  return url.protocol === 'https:' || (url.protocol === 'http:' && LOOPBACK.has(url.hostname))
}

export function ConnectButton({ label, role = 'job_search' }: { label: string; role?: MailRole }) {
  const [error, setError] = useState<string | null>(null)
  const connect = useMutation({
    mutationFn: () => apiFetch<{ authorize_url: string }>(forRole('/mail/connect', role), { method: 'POST' }),
    onSuccess: (started) => {
      // only ever navigate to a secure web address, whatever the server answered; plain http only
      // to this computer (the scripted Google of the demo and e2e stack answers there)
      if (!safeSignInAddress(new URL(started.authorize_url, window.location.origin)))
        return setError('Google sign-in could not be started. Please try again.')
      window.location.assign(started.authorize_url)
    },
    onError: (e) => setError(messageOf(e)),
  })
  return (
    <div className="space-y-2">
      <Button
        type="button"
        disabled={connect.isPending}
        onClick={() => {
          setError(null)
          connect.mutate()
        }}
      >
        {label}
      </Button>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  )
}

