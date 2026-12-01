import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { stubApi } from '@/test/api'
import { SentQuestions } from './SentQuestions'

const ITEM = {
  draft_id: 'd1',
  job_id: 'j1',
  job_title: 'Backend Engineer',
  company_name: 'Acme',
  kind: 'connection_request',
  recipient_name: 'Priya Rao',
  recipient_contact_id: 'p1',
}
const EMAIL = { ...ITEM, draft_id: 'd2', kind: 'email', recipient_contact_id: null }

function renderIt(items: unknown[], onAsking = vi.fn()) {
  const calls = stubApi((call) => {
    if (call.path === '/outreach/to-ask') return { items }
    if (call.path.endsWith('/sent/ask-dismissed')) return {}
    if (call.path.endsWith('/sent')) return { record_id: 'r1', job_state: 'inquired' }
    return undefined
  })
  const view = render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <SentQuestions onAsking={onAsking} />
    </QueryClientProvider>,
  )
  return Object.assign(calls, { unmount: view.unmount })
}

afterEach(() => vi.unstubAllGlobals())

describe('SentQuestions', () => {
  it('test_004_FR020_unmounting_mid_question_releases_the_panel', async () => {
    const onAsking = vi.fn()
    const view = renderIt([ITEM], onAsking)
    await waitFor(() => expect(onAsking).toHaveBeenLastCalledWith(true))
    view.unmount()
    expect(onAsking).toHaveBeenLastCalledWith(false)
  })

  it('test_004_FR020_asks_with_only_yes_and_not_yet', async () => {
    const onAsking = vi.fn()
    renderIt([ITEM], onAsking)
    const asked = await screen.findByRole('group', { name: 'Did you send it?' })
    expect(asked).toHaveTextContent(
      'Did you send the connection request to Priya Rao for Backend Engineer at Acme?',
    )
    expect(Array.from(asked.querySelectorAll('button, a')).map((b) => b.textContent)).toEqual([
      'Yes',
      'Not yet',
    ])
    await waitFor(() => expect(onAsking).toHaveBeenLastCalledWith(true))
  })

  it('test_004_FR021_yes_records_it_with_the_drafts_contact', async () => {
    const onAsking = vi.fn()
    const calls = renderIt([ITEM], onAsking)
    await userEvent.click(await screen.findByRole('button', { name: 'Yes' }))
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/drafts/d1/sent')?.body).toEqual({ contact_id: 'p1' }),
    )
    expect(await screen.findByText(/Noted/)).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Yes' })).toBeNull()
    await waitFor(() => expect(onAsking).toHaveBeenLastCalledWith(false))
  })

  it('test_004_FR022_an_emails_yes_is_the_application', async () => {
    const calls = renderIt([EMAIL])
    await userEvent.click(await screen.findByRole('button', { name: 'Yes' }))
    expect(screen.queryByRole('button', { name: 'Application' })).toBeNull()
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/drafts/d2/sent')?.body).toEqual({
        purpose: 'application',
      }),
    )
  })

  it('test_004_FR020_not_yet_is_asked_only_once', async () => {
    const calls = renderIt([ITEM])
    await userEvent.click(await screen.findByRole('button', { name: 'Not yet' }))
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/drafts/d1/sent/ask-dismissed')).toBe(true),
    )
    expect(calls.some((c) => c.path === '/drafts/d1/sent')).toBe(false)
  })

  it('shows_nothing_when_there_is_nothing_to_ask', async () => {
    const onAsking = vi.fn()
    const calls = renderIt([], onAsking)
    await waitFor(() => expect(calls.some((c) => c.path === '/outreach/to-ask')).toBe(true))
    expect(screen.queryByText(/Did you send/)).toBeNull()
    expect(onAsking).not.toHaveBeenCalledWith(true)
  })
})
