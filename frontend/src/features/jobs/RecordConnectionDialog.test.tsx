import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { type Call, problem, stubApi } from '@/test/api'
import { RecordConnectionDialog } from './RecordConnectionDialog'

const CONTACTS = {
  contacts: [
    { contact_id: 'c1', kind: 'hiring_manager', name: 'Priya Rao', role: 'Engineering Manager' },
  ],
  kinds: ['recruiter', 'hiring_manager', 'engineer', 'other'],
}
const DONE = { id: 'r1', status: 'pending', job_state: 'inquired', undo_until: '2026-12-08T09:00:00Z' }

function renderIt(answer: (call: Call) => unknown = () => DONE) {
  const onDone = vi.fn()
  const calls = stubApi((call) => {
    if (call.path === '/jobs/j1/recipients') return CONTACTS
    if (call.method === 'POST' && call.path === '/jobs/j1/connections') return answer(call)
    return undefined
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RecordConnectionDialog jobId="j1" today="2026-12-02" onDone={onDone} onCancel={() => {}} />
    </QueryClientProvider>,
  )
  const posts = () => calls.filter((c) => c.method === 'POST')
  return { posts, onDone }
}

afterEach(() => vi.unstubAllGlobals())

describe('RecordConnectionDialog', () => {
  it('test_US1_AS1_records_a_picked_contact_dated_today', async () => {
    const { posts, onDone } = renderIt()
    await screen.findByRole('option', { name: 'Priya Rao (Engineering Manager)' })
    await userEvent.selectOptions(screen.getByLabelText('Contact'), 'c1')
    await userEvent.click(screen.getByRole('button', { name: 'Record' }))
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(posts()[0]?.body).toEqual({ contact_ref: 'contact:c1', sent_on: '2026-12-02' })
  })

  it('test_US1_AS2_AS3_a_new_person_with_an_earlier_date', async () => {
    const { posts } = renderIt()
    await screen.findByLabelText('Contact')
    await userEvent.click(screen.getByRole('radio', { name: 'Someone new' }))
    await userEvent.type(screen.getByLabelText('Name'), 'Arjun Mehta')
    await userEvent.type(screen.getByLabelText('Role (optional)'), 'Recruiter')
    const date = screen.getByLabelText('Sent on')
    expect(date).toHaveAttribute('max', '2026-12-02')
    await userEvent.clear(date)
    await userEvent.type(date, '2026-11-30')
    await userEvent.click(screen.getByRole('button', { name: 'Record' }))
    await waitFor(() => expect(posts()).toHaveLength(1))
    expect(posts()[0]?.body).toEqual({
      new_contact: { name: 'Arjun Mehta', role: 'Recruiter' },
      sent_on: '2026-11-30',
    })
  })

  it('test_FR005_asks_before_adding_the_company', async () => {
    const { posts, onDone } = renderIt((call) =>
      (call.body as { add_company?: boolean }).add_company
        ? DONE
        : problem(409, 'Conflict', {
            reason: 'company_not_listed',
            detail: 'Acme is not on your company list. Add it first?',
          }),
    )
    await screen.findByLabelText('Contact')
    await userEvent.click(screen.getByRole('radio', { name: 'Someone new' }))
    await userEvent.type(screen.getByLabelText('Name'), 'Arjun Mehta')
    await userEvent.click(screen.getByRole('button', { name: 'Record' }))
    expect(await screen.findByText('Acme is not on your company list. Add it first?')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Add the company and record' }))
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(posts()[1]?.body).toMatchObject({ add_company: true })
  })

  it('test_FR005_offers_the_same_name_contact', async () => {
    const { posts, onDone } = renderIt((call) =>
      (call.body as { contact_ref?: string }).contact_ref
        ? DONE
        : problem(409, 'Conflict', {
            reason: 'same_name_contact',
            contact_ref: 'contact:c1',
            detail: 'A contact with that name is already listed.',
          }),
    )
    await screen.findByLabelText('Contact')
    await userEvent.click(screen.getByRole('radio', { name: 'Someone new' }))
    await userEvent.type(screen.getByLabelText('Name'), 'priya rao')
    await userEvent.click(screen.getByRole('button', { name: 'Record' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Use that contact' }))
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(posts()[1]?.body).toEqual({ contact_ref: 'contact:c1', sent_on: '2026-12-02' })
  })

  it('test_FR003_says_already_recorded', async () => {
    renderIt(() =>
      problem(409, 'Conflict', {
        reason: 'already_recorded',
        id: 'r0',
        detail: 'A request to this person for this job is open.',
      }),
    )
    await screen.findByRole('option', { name: 'Priya Rao (Engineering Manager)' })
    await userEvent.selectOptions(screen.getByLabelText('Contact'), 'c1')
    await userEvent.click(screen.getByRole('button', { name: 'Record' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'A request to this person for this job is open.',
    )
  })
})
