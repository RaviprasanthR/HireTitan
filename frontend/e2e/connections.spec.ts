import { execSync } from 'node:child_process'
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

// Quickstart 1 of feature 005, part 1: record a connection request on a job page, see it Pending,
// then Undo it. Runs against the compose stack with the synthetic company list (.e2e/seed). Nothing
// is ever sent: HireTitan only records what the person did on LinkedIn.

const resume = fileURLToPath(
  new URL('../../backend/tests/fixtures/resumes/synthetic-mid-2page.pdf', import.meta.url),
)
const root = fileURLToPath(new URL('../..', import.meta.url))
const messages = `${root}/.e2e/fake_gmail/messages`
const acceptance = `${root}/backend/tests/fixtures/mail/acceptances/accept-01.eml`
const keyStatusFile = fileURLToPath(new URL('../../.e2e/fake_llm/key_status', import.meta.url))
const restartWorker = () =>
  execSync(
    process.env.E2E_RESTART_WORKER ??
      'docker compose -p hiretitan-e2e -f docker-compose.yml -f docker-compose.e2e.yml restart worker',
    { cwd: fileURLToPath(new URL('../..', import.meta.url)), stdio: 'inherit' },
  )

test('US1_record_a_connection_request_and_undo', async ({ page, request }) => {
  test.setTimeout(240_000)

  writeFileSync(keyStatusFile, 'working\n')
  expect(
    (await request.post('/api/v1/data/delete-all', { data: { confirm: 'DELETE' } })).status(),
  ).toBe(204)
  restartWorker()
  await page.goto('/')
  await page.getByLabel('Your name').fill('Jane')
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.locator('input[type="file"]').setInputFiles(resume)
  await expect(page.getByRole('heading', { name: 'Check your profile' })).toBeVisible({
    timeout: 90_000,
  })
  await page.getByRole('button', { name: 'Confirm profile' }).click()
  await page.getByLabel('Target roles').fill('Backend Engineer')
  await page.getByLabel('Target roles').press('Enter')
  await page.getByRole('button', { name: 'Finish setup' }).click()
  await expect(page.getByRole('heading', { name: 'Jobs', level: 1 })).toBeVisible()

  // A job at a listed company, added by link only (synthetic).
  const pasted = await request.post('/api/v1/jobs/paste', {
    data: {
      url: 'https://jobs.example.com/alpha/backend-1',
      title: 'Backend Engineer',
      company: 'Example Alpha',
      link_only: true,
    },
  })
  expect(pasted.status()).toBe(201)
  const job = await pasted.json()

  // Record a request to someone new; the job page shows it Pending.
  await page.goto(`/jobs/${job.id}`)
  const section = page.getByRole('region', { name: 'Connection requests' })
  await expect(section).toContainText('No connection requests recorded yet.')
  await section.getByRole('button', { name: 'Record a connection request' }).click()
  await section.getByRole('radio', { name: 'Someone new' }).check()
  await section.getByLabel('Name').fill('Test Person')
  await section.getByLabel('Role (optional)').fill('Hiring Manager')
  await section.getByRole('button', { name: 'Record' }).click()
  await expect(section).toContainText('Test Person')
  await expect(section).toContainText(/Pending, sent \d{4}-\d{2}-\d{2}/)

  // Undo removes it, and the contact added only for it.
  await section.getByRole('button', { name: 'Undo' }).click()
  await expect(section).toContainText('No connection requests recorded yet.')
})

// Quickstart 3 and 5 of feature 005, part 2: a synthetic acceptance email in the fake mailbox turns
// the recorded request Accepted, Home asks about the message, "Write the message" opens Mikasa with
// the request, and recording the LinkedIn message by hand moves it to Messaged. HireTitan sends
// nothing: the message is recorded after the person sent it on LinkedIn.
test('US2_acceptance_email_to_messaged', async ({ page, request }) => {
  test.setTimeout(240_000)

  writeFileSync(keyStatusFile, 'working\n')
  expect(
    (await request.post('/api/v1/data/delete-all', { data: { confirm: 'DELETE' } })).status(),
  ).toBe(204)
  restartWorker()
  rmSync(messages, { recursive: true, force: true })
  mkdirSync(messages, { recursive: true })
  const date = new Date(Date.now() - 60 * 60 * 1000).toUTCString().replace('GMT', '+0000')
  writeFileSync(
    `${messages}/acceptDana.eml`,
    readFileSync(acceptance, 'utf8').replace(/^Date: .*$/m, `Date: ${date}`),
    'utf8',
  )

  await page.goto('/')
  await page.getByLabel('Your name').fill('Jane')
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.locator('input[type="file"]').setInputFiles(resume)
  await expect(page.getByRole('heading', { name: 'Check your profile' })).toBeVisible({
    timeout: 90_000,
  })
  await page.getByRole('button', { name: 'Confirm profile' }).click()
  await page.getByLabel('Target roles').fill('Backend Engineer')
  await page.getByLabel('Target roles').press('Enter')
  await page.getByRole('button', { name: 'Finish setup' }).click()
  await expect(page.getByRole('heading', { name: 'Jobs', level: 1 })).toBeVisible()

  // A request recorded for Dana Fernandes on a job (the name is the email's).
  const job = await (
    await request.post('/api/v1/jobs/paste', {
      data: {
        url: 'https://jobs.example.com/alpha/backend-2',
        title: 'Backend Engineer',
        company: 'Example Alpha',
        link_only: true,
      },
    })
  ).json()
  await page.goto(`/jobs/${job.id}`)
  const section = page.getByRole('region', { name: 'Connection requests' })
  await section.getByRole('button', { name: 'Record a connection request' }).click()
  await section.getByRole('radio', { name: 'Someone new' }).check()
  await section.getByLabel('Name').fill('Dana Fernandes')
  await section.getByRole('button', { name: 'Record' }).click()
  await expect(section).toContainText(/Pending, sent/)

  // Connect Gmail (the scripted Google) and check the mail.
  await page.goto('/settings/gmail')
  await page.getByLabel('Client ID').fill('demo-client.apps.example.invalid')
  await page.getByLabel('Client secret').fill('demo-client-secret-0123456789')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.getByRole('button', { name: 'Connect Gmail' }).click()
  await expect(page.getByText('Connected as jane@example.invalid')).toBeVisible()
  await page.goto('/explore')
  await page.getByRole('button', { name: 'Check job-alert mail' }).click()
  await expect(page.getByText('Mail check finished.')).toBeVisible({ timeout: 120_000 })

  // The request is Accepted and Home asks about the message.
  await page.goto('/')
  const notices = page.getByRole('region', { name: 'Connection requests' })
  await expect(notices).toContainText('Dana Fernandes accepted your connection request')
  await notices.getByRole('button', { name: 'Write the message' }).click()
  const panel = page.getByRole('complementary', { name: 'Mikasa' })
  await expect(panel).toContainText('Write a LinkedIn message to Dana Fernandes')

  // The person sent it on LinkedIn and records it; the request becomes Messaged.
  const people = await (await request.get(`/api/v1/jobs/${job.id}/connections`)).json()
  const recorded = await request.post(`/api/v1/jobs/${job.id}/outreach`, {
    data: { channel: 'linkedin_message', contact_id: people[0].contact?.ref?.replace('contact:', '') },
  })
  expect(recorded.status()).toBe(201)
  await page.goto(`/jobs/${job.id}`)
  await expect(page.getByRole('region', { name: 'Connection requests' })).toContainText('Messaged')
})
