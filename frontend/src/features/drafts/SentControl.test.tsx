import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Draft } from './api'
import { SentControl } from './SentControl'

const OLD = '2026-11-01T10:00:00Z'

function draft(over: Partial<Draft> = {}): Draft {
  return {
    id: 'd1',
    kind: 'email',
    recipient: { contact_id: null, name: 'Priya Rao', role: 'Recruiter', kind: 'recruiter' },
    status: 'ready',
    paused_reason: null,
    text: 'Hi Priya',
    source: 'ai',
    edited: false,
    cited_facts: [],
    failure_reason: null,
    chars: 8,
    over_limit: false,
    updated_at: OLD,
    sent_on: null,
    ask_sent: false,
    ...over,
  } as Draft
}

function stub() {
  const posts: { url: string; body: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      posts.push({ url, body: init?.body ? JSON.parse(String(init.body)) : undefined })
      return new Response(JSON.stringify({}), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  return posts
}

function renderIt(d: Draft) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <SentControl jobId="j1" draft={d} />
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('SentControl', () => {
  it('test_004_FR026_an_email_asks_application_or_question', async () => {
    const posts = stub()
    renderIt(draft())

    await userEvent.click(screen.getByRole('button', { name: 'Mark as sent' }))
    await userEvent.click(screen.getByRole('button', { name: 'An application' }))

    await waitFor(() =>
      expect(posts).toContainEqual({ url: '/api/v1/drafts/d1/sent', body: { purpose: 'application' } }),
    )
  })

  it('test_004_FR024_a_connection_request_asks_who_it_went_to', async () => {
    const posts = stub()
    renderIt(draft({ kind: 'connection_request' }))

    await userEvent.click(screen.getByRole('button', { name: 'Mark as sent' }))
    await userEvent.click(screen.getByRole('button', { name: 'Someone else' }))
    await userEvent.type(screen.getByLabelText('Name'), 'Arjun Mehta')
    await userEvent.click(screen.getByRole('button', { name: 'Record it' }))

    await waitFor(() =>
      expect(posts).toContainEqual({
        url: '/api/v1/drafts/d1/sent',
        body: { new_contact: { name: 'Arjun Mehta' } },
      }),
    )
  })

  it('test_004_FR020_asks_once_when_the_person_comes_back', async () => {
    const posts = stub()
    renderIt(draft({ ask_sent: true }))

    expect(screen.getByText('Did you send the email to Priya Rao?')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Not yet' }))

    await waitFor(() =>
      expect(posts.map((p) => p.url)).toContain('/api/v1/drafts/d1/sent/ask-dismissed'),
    )
  })

  it('test_004_FR020_not_asked_right_after_writing', () => {
    stub()
    renderIt(draft({ ask_sent: true, updated_at: new Date().toISOString() }))

    expect(screen.queryByText(/Did you send/)).toBeNull()
    expect(screen.getByRole('button', { name: 'Mark as sent' })).toBeVisible()
  })

  it('test_004_shows_when_it_was_sent', () => {
    stub()
    renderIt(draft({ sent_on: '2026-11-27' }))
    expect(screen.getByText('You sent this on 2026-11-27.')).toBeVisible()
  })
})
