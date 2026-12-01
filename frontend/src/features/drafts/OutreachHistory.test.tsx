import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { stubApi } from '@/test/api'
import { OutreachHistory } from './OutreachHistory'

const ITEMS = [
  {
    id: 'o1',
    channel: 'email',
    purpose: 'application',
    sent_on: '2026-11-27',
    contact_id: null,
    draft_id: 'd1',
    undone: false,
  },
  {
    id: 'o2',
    channel: 'connection_request',
    purpose: null,
    sent_on: '2026-11-20',
    contact_id: 'c1',
    draft_id: 'd2',
    undone: true,
  },
]

function renderIt() {
  const calls = stubApi((call) => {
    if (call.path === '/jobs/j1/outreach') return { items: ITEMS }
    if (call.path === '/outreach/o1/undo') return {}
    return undefined
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <OutreachHistory jobId="j1" />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => vi.unstubAllGlobals())

describe('OutreachHistory', () => {
  it('test_004_FR025_lists_what_was_sent_and_hides_undone_records', async () => {
    renderIt()
    expect(await screen.findByText('Email (application), sent on 2026-11-27')).toBeVisible()
    expect(screen.queryByText(/Connection request/)).toBeNull()
  })

  it('test_004_FR025_undo_asks_the_server', async () => {
    const calls = renderIt()
    await userEvent.click(await screen.findByRole('button', { name: 'Undo' }))
    await waitFor(() =>
      expect(calls.some((c) => c.method === 'POST' && c.path === '/outreach/o1/undo')).toBe(true),
    )
  })
})
