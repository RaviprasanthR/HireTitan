import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type Call, stubApi } from '@/test/api'
import { MailAccounts } from './MailAccounts'

type Account = {
  role: 'job_search' | 'linkedin'
  state: 'not_connected' | 'connected' | 'needs_reconnect' | 'same_as_job_search'
  address: string | null
  connected_at: string | null
  last_error: string | null
}

const jobSearch: Account = {
  role: 'job_search',
  state: 'connected',
  address: 'jobseeker@example.invalid',
  connected_at: '2026-12-01T08:00:00Z',
  last_error: null,
}
const sameAsJobSearch: Account = {
  role: 'linkedin',
  state: 'same_as_job_search',
  address: null,
  connected_at: null,
  last_error: null,
}
const linkedin: Account = {
  role: 'linkedin',
  state: 'connected',
  address: 'social@example.invalid',
  connected_at: '2026-12-02T08:00:00Z',
  last_error: null,
}

let calls: Call[]
let assign: ReturnType<typeof vi.fn>

beforeEach(() => {
  assign = vi.fn()
  vi.stubGlobal('location', { ...window.location, assign })
  calls = stubApi((call) => {
    if (call.method === 'POST' && call.path.startsWith('/mail/connect'))
      return { authorize_url: 'https://accounts.example.invalid/auth?state=s' }
    if (call.method === 'DELETE' && call.path.startsWith('/mail/connection'))
      return { revoked: true }
    return undefined
  })
})
afterEach(() => vi.unstubAllGlobals())

function renderAccounts(accounts: Account[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MailAccounts accounts={accounts} />
    </QueryClientProvider>,
  )
  return screen.getByRole('region', { name: 'Gmail accounts' })
}

describe('MailAccounts', () => {
  it('FR021 shows LinkedIn mail as read from the job-search account by default', () => {
    const section = renderAccounts([jobSearch, sameAsJobSearch])

    expect(within(section).getByText('jobseeker@example.invalid')).toBeInTheDocument()
    expect(within(section).getByText('Same as job-search account')).toBeInTheDocument()
    expect(within(section).getByRole('button', { name: 'Use a different account' })).toBeVisible()
    expect(within(section).queryByRole('button', { name: /disconnect/i })).not.toBeInTheDocument()
  })

  it('US5 AS1 a different account is connected in two steps, after the test-user note', async () => {
    const section = renderAccounts([jobSearch, sameAsJobSearch])

    // nothing to connect until a different account is chosen, then the steps in order
    expect(within(section).queryByRole('button', { name: 'Connect LinkedIn account' })).toBeNull()
    await userEvent.click(within(section).getByRole('button', { name: 'Use a different account' }))

    expect(within(section).getByText(/same google client you already saved/i)).toBeInTheDocument()
    expect(within(section).getByText('Waits for step 1')).toBeInTheDocument()
    expect(within(section).queryByRole('button', { name: 'Connect LinkedIn account' })).toBeNull()
    await userEvent.click(within(section).getByRole('button', { name: 'I have added it' }))
    expect(within(section).getByRole('link', { name: /setup guide/i })).toHaveAttribute(
      'href',
      expect.stringContaining('docs/gmail-setup.md'),
    )
    await userEvent.click(within(section).getByRole('button', { name: 'Connect LinkedIn account' }))

    expect(calls.some((c) => c.method === 'POST' && c.path === '/mail/connect?role=linkedin')).toBe(
      true,
    )
    await vi.waitFor(() =>
      expect(assign).toHaveBeenCalledWith('https://accounts.example.invalid/auth?state=s'),
    )
  })

  it('EC a LinkedIn account can be set up before the job-search account is connected', async () => {
    const section = renderAccounts([{ ...jobSearch, state: 'not_connected', address: null }, sameAsJobSearch])

    expect(within(section).getByText('Not connected')).toBeInTheDocument()
    expect(within(section).getByRole('button', { name: 'Use a different account' })).toBeVisible()
  })

  it('FR025 a connected LinkedIn account is disconnected on its own, after a confirmation', async () => {
    const section = renderAccounts([jobSearch, linkedin])

    expect(within(section).getByText('social@example.invalid')).toBeInTheDocument()
    await userEvent.click(within(section).getByRole('button', { name: 'Disconnect' }))
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false) // asks first
    await userEvent.click(await screen.findByRole('button', { name: 'Disconnect LinkedIn account' }))

    expect(
      calls.some((c) => c.method === 'DELETE' && c.path === '/mail/connection?role=linkedin'),
    ).toBe(true)
  })

  it('FR024 a LinkedIn account that needs reconnecting says so and can reconnect', async () => {
    const section = renderAccounts([
      jobSearch,
      { ...linkedin, state: 'needs_reconnect', last_error: 'Gmail access has ended.' },
    ])

    expect(within(section).getByRole('alert')).toHaveTextContent(/needs reconnecting/i)
    expect(within(section).getByRole('alert')).toHaveTextContent('Gmail access has ended.')
    await userEvent.click(within(section).getByRole('button', { name: 'Reconnect LinkedIn account' }))

    expect(calls.some((c) => c.method === 'POST' && c.path === '/mail/connect?role=linkedin')).toBe(
      true,
    )
  })

  it('FR024 a job-search account that needs reconnecting is not hidden by the LinkedIn one', () => {
    const section = renderAccounts([{ ...jobSearch, state: 'needs_reconnect' }, linkedin])

    expect(within(section).getByRole('alert')).toHaveTextContent(/job-search account needs reconnecting/i)
  })
})
