import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { stubApi } from '@/test/api'
import { ConnectionsSection } from './ConnectionsSection'

const ITEM = {
  id: 'r1',
  job: { ref: 'job:j1', title: 'Backend Engineer', company: 'Acme' },
  contact: {
    ref: 'contact:c1',
    name: 'Priya Rao',
    role: 'Engineering Manager',
    linkedin_url: null,
  },
  contact_name: 'Priya Rao',
  sent_on: '2026-11-30',
  status: 'pending',
  accepted_on: null,
  messaged_on: null,
  closed_on: null,
  last_change_on: '2026-11-30',
  days_since_change: 2,
  undo_until: '2099-12-07T09:00:00Z',
  outreach_record_id: 'o1',
}

function renderIt(items: unknown[] = [ITEM]) {
  const calls = stubApi((call) => {
    if (call.path === '/jobs/j1/connections') return items
    if (call.path === '/outreach/o1/undo') return {}
    if (call.path.startsWith('/connections/r1/')) return ITEM
    if (call.path === '/jobs/j1/recipients') return { contacts: [], kinds: [] }
    return undefined
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <ConnectionsSection jobId="j1" />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => vi.unstubAllGlobals())

describe('ConnectionsSection', () => {
  it('test_FR019_shows_each_request_with_status_contact_and_date', async () => {
    renderIt()
    expect(await screen.findByText('Priya Rao')).toBeVisible()
    expect(screen.getByText('Engineering Manager')).toBeVisible()
    expect(screen.getByText('Pending, sent 2026-11-30')).toBeVisible()
  })

  it('test_US1_AS5_undo_removes_the_recording', async () => {
    const calls = renderIt()
    await userEvent.click(await screen.findByRole('button', { name: 'Undo' }))
    await waitFor(() =>
      expect(calls.some((c) => c.method === 'POST' && c.path === '/outreach/o1/undo')).toBe(true),
    )
  })

  it('test_US1_the_record_button_opens_the_dialog', async () => {
    renderIt([])
    expect(await screen.findByText('No connection requests recorded yet.')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Record a connection request' }))
    expect(screen.getByRole('form', { name: 'Record a connection request' })).toBeVisible()
  })

  it('test_FR009_a_pending_request_is_marked_accepted_or_gave_up_by_hand', async () => {
    const calls = renderIt()
    await userEvent.click(await screen.findByRole('button', { name: 'Accepted' }))
    await userEvent.click(screen.getByRole('button', { name: 'Gave up' }))
    await waitFor(() =>
      expect(
        calls
          .filter((c) => c.method === 'POST' && c.path === '/connections/r1/status')
          .map((c) => c.body),
      ).toEqual([{ status: 'accepted' }, { status: 'gave_up' }]),
    )
  })

  it('test_FR006_undo_of_a_status_change_restores_it', async () => {
    const calls = renderIt([
      { ...ITEM, status: 'gave_up', closed_on: '2026-12-01', last_change_on: '2026-12-01' },
    ])
    expect(await screen.findByText('Gave up on 2026-12-01')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Accepted' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }))
    await waitFor(() =>
      expect(calls.some((c) => c.method === 'POST' && c.path === '/connections/r1/undo')).toBe(
        true,
      ),
    )
  })
})
