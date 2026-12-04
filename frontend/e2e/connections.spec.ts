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

// Quickstart 7 of feature 005 (US5): LinkedIn mail from a second Gmail account. Two fake inboxes:
// LinkedIn mail is read only from the LinkedIn account's folder, a Naukri alert only from the
// job-search account's folder; the same mail in the other folder is never looked at.
const linkedinMessages = `${root}/.e2e/fake_gmail_linkedin/messages`
const profileFile = `${root}/.e2e/fake_gmail/profile.json`
const alerts = `${root}/backend/tests/fixtures/mail`
const redated = (path: string, when: Date) =>
  readFileSync(path, 'utf8').replace(
    /^Date: .*$/m,
    `Date: ${when.toUTCString().replace('GMT', '+0000')}`,
  )

test('US5_linkedin_mail_from_a_second_gmail_account', async ({ page, request }) => {
  test.setTimeout(300_000)

  writeFileSync(keyStatusFile, 'working\n')
  expect(
    (await request.post('/api/v1/data/delete-all', { data: { confirm: 'DELETE' } })).status(),
  ).toBe(204)
  restartWorker()
  for (const folder of [messages, linkedinMessages]) {
    rmSync(folder, { recursive: true, force: true })
    mkdirSync(folder, { recursive: true })
  }
  writeFileSync(profileFile, JSON.stringify({ address: 'jane@example.invalid' }))
  const hourAgo = new Date(Date.now() - 60 * 60 * 1000)
  // job-search inbox: a Naukri alert (read), and a LinkedIn alert (not looked at once LinkedIn has
  // an account of its own)
  writeFileSync(`${messages}/naukriAlert.eml`, redated(`${alerts}/eml/naukri-01.eml`, hourAgo))
  writeFileSync(`${messages}/linkedinDecoy.eml`, redated(`${alerts}/eml/linkedin-01.eml`, hourAgo))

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

  // The job-search account, then a different account for LinkedIn.
  await page.goto('/settings/gmail')
  await page.getByLabel('Client ID').fill('demo-client.apps.example.invalid')
  await page.getByLabel('Client secret').fill('demo-client-secret-0123456789')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.getByRole('button', { name: 'Connect Gmail' }).click()
  await expect(page.getByText('Connected as jane@example.invalid')).toBeVisible()

  const accounts = page.getByRole('region', { name: 'Gmail accounts' })
  await expect(accounts).toContainText('Same as job-search account')
  writeFileSync(profileFile, JSON.stringify({ address: 'social@example.invalid' })) // who signs in
  await accounts.getByRole('button', { name: 'Use a different account' }).click()
  await expect(accounts).toContainText(/test user/i)
  await accounts.getByRole('button', { name: 'I have added it' }).click()
  await accounts.getByRole('button', { name: 'Connect LinkedIn account' }).click()
  await expect(accounts).toContainText('social@example.invalid')
  writeFileSync(profileFile, JSON.stringify({ address: 'jane@example.invalid' }))

  // LinkedIn's own inbox: a LinkedIn alert (read) and a Naukri alert (not looked at). Only mail
  // from after the account was connected is read, so these are dated now.
  await page.waitForTimeout(2000)
  const now = new Date()
  writeFileSync(
    `${linkedinMessages}/linkedinDigest.eml`,
    redated(`${alerts}/alerts/linkedin-digest-01.eml`, now),
  )
  writeFileSync(`${linkedinMessages}/naukriDecoy.eml`, redated(`${alerts}/eml/naukri-02.eml`, now))

  await page.goto('/explore')
  await page.getByRole('button', { name: 'Check job-alert mail' }).click()
  await expect(page.getByText('Mail check finished.')).toBeVisible({ timeout: 120_000 })

  // Exactly the two right emails were read: the Naukri alert and the LinkedIn digest.
  const runs = await (await request.get('/api/v1/search/runs')).json()
  const mail = runs.items[0].mail
  expect([mail.emails_listed, mail.emails_read, mail.ended]).toEqual([2, 2, 'finished'])
  expect(mail.accounts).toEqual([
    { role: 'job_search', ended: 'finished' },
    { role: 'linkedin', ended: 'finished' },
  ])
  await expect(page.getByText('Senior Backend Engineer').first()).toBeVisible()

  // Disconnecting the LinkedIn account leaves the job-search account as it was.
  await page.goto('/settings/gmail')
  await accounts.getByRole('button', { name: 'Disconnect' }).click()
  await page.getByRole('button', { name: 'Disconnect LinkedIn account' }).click()
  await expect(accounts).toContainText('Same as job-search account')
  await expect(page.getByText('Connected as jane@example.invalid')).toBeVisible()
})
