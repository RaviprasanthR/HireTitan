import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApplicationsNotice } from './ApplicationsNotice'

const FUTURE = '2999-01-01T00:00:00Z'

function stub(count: number, listFails = false) {
  const posts: { url: string; body: unknown }[] = []
  const reply = (body: unknown, status = 200) =>
    new Response(status === 204 ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posts.push({ url, body: init.body ? JSON.parse(String(init.body)) : undefined })
        return url.endsWith('/seen') ? reply(null, 204) : reply({ job_id: 'j1' })
      }
      if (url.endsWith('/mail/applications/notice')) return reply({ count })
      if (listFails) return reply({ title: 'Server error', detail: 'Server error' }, 500)
      return reply({
        items: [
          {
            id: 'r1',
            platform: 'linkedin',
            company: 'Acme',
            title: 'Software Engineer',
            change: 'created',
            job_id: 'j1',
            candidates: [],
            undo_until: FUTURE,
            undone: false,
          },
          {
            id: 'r2',
            platform: 'workable',
            company: 'Globex',
            title: 'Engineer',
            change: 'left_for_person',
            job_id: null,
            candidates: [
              { id: 'a', title: 'Engineer' },
              { id: 'b', title: 'Engineer II' },
            ],
            undo_until: FUTURE,
            undone: false,
          },
        ],
      })
    }),
  )
  return posts
}

function renderIt() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ApplicationsNotice />
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('ApplicationsNotice', () => {
  it('test_004_FR016a_a_list_that_fails_to_load_says_so', async () => {
    stub(1, true)
    renderIt()
    await userEvent.click(await screen.findByRole('button', { name: /1 application added/ }))
    expect(await screen.findByRole('alert')).toBeVisible()
  })

  it('test_004_FR016a_nothing_when_nothing_changed', async () => {
    stub(0)
    const { container } = renderIt()
    await waitFor(() => expect(fetch).toHaveBeenCalled())
    expect(container).toBeEmptyDOMElement()
  })

  it('test_004_FR016a_FR016_opens_the_list_marks_it_seen_and_undoes', async () => {
    const posts = stub(2)
    renderIt()

    await userEvent.click(await screen.findByRole('button', { name: '2 applications added from email' }))

    expect(await screen.findByText('Software Engineer at Acme: Added to In pipeline')).toBeVisible()
    await waitFor(() => expect(posts.map((p) => p.url)).toContain('/api/v1/mail/applications/seen'))
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }))
    await waitFor(() =>
      expect(posts.map((p) => p.url)).toContain('/api/v1/mail/applications/r1/undo'),
    )
  })

  it('test_004_FR013_the_person_picks_the_job_when_two_could_match', async () => {
    const posts = stub(1)
    renderIt()

    await userEvent.click(await screen.findByRole('button', { name: '1 application added from email' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Engineer II' }))

    await waitFor(() =>
      expect(posts).toContainEqual({
        url: '/api/v1/mail/applications/r2/resolve',
        body: { job_id: 'b' },
      }),
    )
  })
})
