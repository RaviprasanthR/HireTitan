import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PREPARE_EVENT } from '@/features/assistant/prepared'
import { stubApi } from '@/test/api'
import { ConnectionsTab } from './ConnectionsTab'

const row = (over: Record<string, unknown> = {}) => ({
  id: 'r1',
  job: { ref: 'job:j1', title: 'Backend Engineer', company: 'Acme' },
  contact: {
    ref: 'contact:c1',
    name: 'Priya Rao',
    role: 'Engineering Manager',
    linkedin_url: 'https://www.linkedin.com/in/priya-rao',
  },
  contact_name: 'Priya Rao',
  sent_on: '2026-11-20',
  status: 'pending',
  accepted_on: null,
  messaged_on: null,
  closed_on: null,
  last_change_on: '2026-11-20',
  days_since_change: 14,
  undo_until: null,
  outreach_record_id: 'o1',
  ...over,
})

function renderIt(items: unknown[]) {
  const calls = stubApi((call) => {
    if (call.method === 'GET' && call.path.startsWith('/connections')) {
      const status = new URL(`http://x${call.path}`).searchParams.get('status')
      return items.filter((i) => !status || (i as { status: string }).status === status)
    }
    if (call.method === 'POST') return row()
    return undefined
  })
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ConnectionsTab />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => vi.unstubAllGlobals())

describe('ConnectionsTab', () => {
  it('test_US4_AS1_lists_each_request_with_its_columns_and_links', async () => {
    renderIt([row()])
    const table = await screen.findByRole('table', { name: 'Connection requests' })
    const headers = within(table)
      .getAllByRole('columnheader')
      .map((h) => h.textContent)
    expect(headers.slice(0, 7)).toEqual([
      'Person',
      'Role',
      'Company',
      'Job',
      'Sent',
      'Status',
      'Days since last change',
    ])
    expect(within(table).getByRole('link', { name: 'Priya Rao' })).toHaveAttribute(
      'href',
      'https://www.linkedin.com/in/priya-rao',
    )
    expect(within(table).getByRole('link', { name: 'Backend Engineer' })).toHaveAttribute(
      'href',
      '/jobs/j1',
    )
    expect(within(table).getByText('Engineering Manager')).toBeVisible()
    expect(within(table).getByText('Acme')).toBeVisible()
    expect(within(table).getByText('Pending')).toBeVisible()
    expect(within(table).getByText('14')).toBeVisible()
  })

  it('test_FR020_a_deleted_contact_shows_the_stored_name_without_a_link', async () => {
    renderIt([row({ contact: null, contact_name: 'Asha Iyer' })])
    expect(await screen.findByText('Asha Iyer')).toBeVisible()
    expect(screen.queryByRole('link', { name: 'Asha Iyer' })).toBeNull()
  })

  it('test_US4_AS2_the_status_filter_asks_for_only_that_status', async () => {
    const calls = renderIt([row(), row({ id: 'r2', status: 'gave_up', contact: null, contact_name: 'Ben' })])
    await screen.findByText('Priya Rao')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Status' }), 'pending')
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/connections?status=pending')).toBe(true),
    )
    await waitFor(() => expect(screen.queryByText('Ben')).toBeNull())
  })

  it('test_FR018_row_actions_change_the_status_as_on_the_job_page', async () => {
    const calls = renderIt([row()])
    await userEvent.click(await screen.findByRole('button', { name: 'Accepted' }))
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST')).toEqual({
        method: 'POST',
        path: '/connections/r1/status',
        body: { status: 'accepted' },
      }),
    )
  })

  it('test_FR018_an_accepted_request_offers_to_write_the_message', async () => {
    renderIt([row({ status: 'accepted', accepted_on: '2026-12-01' })])
    const heard: CustomEvent[] = []
    window.addEventListener(PREPARE_EVENT, (e) => heard.push(e as CustomEvent), { once: true })
    await userEvent.click(await screen.findByRole('button', { name: 'Write the message' }))
    expect(heard[0]?.detail.text).toMatch(/LinkedIn message to Priya Rao for Backend Engineer at Acme/)
  })

  it('test_US4_shows_an_empty_state', async () => {
    renderIt([])
    expect(await screen.findByText('No connection requests recorded yet.')).toBeVisible()
  })
})
