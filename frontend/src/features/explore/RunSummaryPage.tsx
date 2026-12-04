import { useState } from 'react'
import type { components } from '@/api/schema'
import { Link, useParams } from 'react-router'
import { BackButton } from '@/components/BackButton'
import { ChartRow } from '@/components/FlowChart'
import { MailFlow, OutcomeDonut, SearchFlow } from './SearchFlow'
import { Button } from '@/components/ui/button'
import { OUTCOME_LABELS, formatDate, useRestore, useRun, useSkipped } from './api'

function companyResult(result: string, jobs: number, error: string | null): string {
  switch (result) {
    case 'ok':
      return `${jobs} jobs`
    case 'no_jobs':
      return 'No jobs listed'
    case 'failed':
      return `Failed${error ? `: ${error}` : ''}`
    case 'blocked':
      return 'Blocked: the site does not allow automatic reading. Check manually.'
    case 'unreadable':
      return 'Could not be read. Check manually.'
    default:
      return result
  }
}

function SkippedJobs({ runId }: { runId: string }) {
  const skipped = useSkipped(runId)
  const restore = useRestore()
  const items = skipped.data?.pages.flatMap((page) => page.items) ?? []
  if (skipped.isPending) return <p>Loading…</p>
  if (items.length === 0) return <p>No jobs were left out in this search.</p>
  return (
    <>
      <ul aria-label="Skipped jobs" className="space-y-2">
        {items.map((job) => (
          <li
            key={job.id}
            className="flex flex-wrap items-center justify-between gap-3 border-t border-divider py-3 first:border-t-0"
          >
            <span className="min-w-0">
              <Link to={`/jobs/${job.id}`} className="font-medium text-link underline">
                {job.title}
              </Link>
              <span className="flex flex-wrap gap-x-4 text-sm text-muted-small">
                <span>{job.company_name}</span>
                <span>{job.decision?.reason}</span>
              </span>
            </span>
            {job.state === 'skipped' ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={restore.isPending}
                onClick={() => restore.mutate(job.id)}
              >
                Restore
              </Button>
            ) : (
              <span className="text-sm text-success">Restored</span>
            )}
          </li>
        ))}
      </ul>
      {skipped.hasNextPage && (
        <Button type="button" variant="outline" onClick={() => void skipped.fetchNextPage()}>
          Load more
        </Button>
      )}
    </>
  )
}

const UNREADABLE_WHY: Record<string, string> = {
  unreadable: 'a layout HireTitan does not know',
  needs_ai: 'waiting for the AI to read it',
  no_jobs: 'no jobs in it',
}

const NEEDS_A_LOOK = new Set(['failed', 'blocked', 'unreadable'])

function minutesBetween(start: string | null, end: string | null): string | null {
  if (!start || !end) return null
  const minutes = Math.round((Date.parse(end) - Date.parse(start)) / 60_000)
  if (!Number.isFinite(minutes) || minutes < 0) return null
  return minutes < 1 ? 'took under a minute' : `took ${minutes} min`
}

/** What one search found, read and left out: a flow of steps and a bar first, then the details
 * (companies to check, left-out jobs to restore, every company) on request. */
type MailPart = NonNullable<components['schemas']['SearchRunSummary']['mail']>

/** Why a check that ended normally has nothing to show, in plain words (feature 002c, US5). */
function MailNote({ mail, jobsFound }: { mail: MailPart; jobsFound: number }) {
  if (mail.ended !== 'finished' || jobsFound > 0) return null
  let text: string | null = null
  if (mail.emails_listed === 0) {
    text =
      'Gmail returned no mail from your job sites in the last 24 hours. If you expected some, check that the senders are right.'
  } else if (mail.emails_skipped === mail.emails_listed) {
    text = `All ${mail.emails_listed} emails were already read by an earlier check.`
  } else if (mail.emails_read > 0) {
    text = `${mail.emails_read} emails were looked at, but none held a job alert HireTitan could read.`
  }
  if (text === null) return null
  return (
    <p role="status" aria-label="Mail check result" className="text-sm">
      {text}{' '}
      {mail.emails_listed === 0 && (
        <Link to="/settings/gmail" className="text-link underline">
          Open the sender list
        </Link>
      )}
    </p>
  )
}

export function RunSummaryPage() {
  const { id = '' } = useParams()
  const run = useRun(id)
  const [details, setDetails] = useState(false)
  const [showLeftOut, setShowLeftOut] = useState(false)
  if (run.isPending) return <p>Loading…</p>
  if (run.isError) return <p role="alert">Could not load this search.</p>
  const data = run.data
  const leftOutByAi = Math.max(0, data.judged_by_ai - data.kept)
  const leftOut = data.skipped_by_rules + leftOutByAi
  const toCheck = data.companies.filter((company) => NEEDS_A_LOOK.has(company.result))
  const mail = data.mode === 'mail_alerts' ? data.mail : null
  const took = minutesBetween(data.started_at, data.finished_at)
  const outcome = data.outcome ? (OUTCOME_LABELS[data.outcome] ?? data.outcome) : 'Running'

  return (
    <section className="space-y-5">
      <BackButton to="/explore" />
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold">
            {mail ? 'Mail check summary' : 'Search summary'}
          </h1>
          <p className="flex flex-wrap gap-x-4 text-muted-small">
            <span>{formatDate(data.started_at)}</span>
            <span>{outcome}</span>
            {took && <span>{took}</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-expanded={details}
            aria-controls="search-details"
            onClick={() => setDetails(!details)}
          >
            {details ? 'Hide details' : 'Show details'}
          </Button>
          <Button asChild variant="ghost" size="sm">
            <Link to="/search/history">Search history</Link>
          </Button>
        </div>
      </header>

      {mail ? (
        <ChartRow>
          <MailFlow
            counts={{
              emailsRead: mail.emails_read,
              emailsNew: Math.max(0, mail.emails_listed - mail.emails_skipped),
              unreadable: mail.emails_unreadable,
              alreadyRead: mail.emails_skipped,
              jobsFound: data.jobs_found,
              byRules: data.skipped_by_rules,
              added: data.added,
              merged: data.merged,
            }}
          />
          <OutcomeDonut added={data.added} merged={data.merged} leftOut={data.skipped_by_rules} />
        </ChartRow>
      ) : (
        <ChartRow>
          <SearchFlow
            counts={{
              companiesRead: data.companies_read,
              companiesTotal: data.companies_total,
              toCheck: toCheck.length,
              jobsFound: data.jobs_found,
              byRules: data.skipped_by_rules,
              judgedByAi: data.judged_by_ai,
              byAi: leftOutByAi,
              added: data.added,
              merged: data.merged,
            }}
          />
          <OutcomeDonut added={data.added} merged={data.merged} leftOut={leftOut} />
        </ChartRow>
      )}

      {mail && <MailNote mail={mail} jobsFound={data.jobs_found} />}
      {mail?.more_remaining && (
        <p className="text-sm text-warning">
          There was more mail than one check reads, so the rest waits for the next check.
        </p>
      )}
      {mail?.ended === 'access_ended' && (
        <div className="space-y-1 text-sm">
          {(mail.accounts ?? [])
            .filter((account) => account.ended === 'access_ended')
            .map((account) => (
              <p key={account.role} className="text-warning">
                {`${account.role === 'linkedin' ? 'LinkedIn' : 'Job-search'} account: Gmail access has ended.`}
              </p>
            ))}
          <p>
            <Link to="/settings/gmail" className="text-link underline">
              Open Settings to connect Gmail again
            </Link>
          </p>
        </div>
      )}

      {(data.ai_note || data.stop_message) && (
        <div className="space-y-1 text-sm">
          {data.ai_note && <p className="text-warning">{data.ai_note}</p>}
          {data.stop_message && <p>{data.stop_message}</p>}
        </div>
      )}

      {details && (
        <div id="search-details" className="space-y-4">
          {mail && data.not_checked_by_ai > 0 && (
            <p className="text-sm">
              Jobs from alert emails have no description yet, so the AI did not check them. Add a
              description to a job and the AI will look at it.
            </p>
          )}
          {mail && mail.already_in_pipeline.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-lg font-semibold">Already in your pipeline</h2>
              <ul aria-label="Already in your pipeline" className="space-y-1">
                {mail.already_in_pipeline.map((job) => (
                  <li key={job.job_id} className="rounded-md bg-surface px-3 py-2 text-sm">
                    <Link to={`/jobs/${job.job_id}`} className="font-medium text-link underline">
                      {job.title}
                    </Link>
                    <span className="ml-4 text-muted-small">{job.company}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {mail && mail.unreadable.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-lg font-semibold">Emails HireTitan could not read</h2>
              <ul aria-label="Emails that could not be read" className="space-y-1">
                {mail.unreadable.map((email, index) => (
                  <li
                    key={`${email.sender}:${email.received_at}:${index}`}
                    className="flex flex-wrap justify-between gap-3 rounded-md bg-surface px-3 py-2 text-sm"
                  >
                    <span className="flex flex-wrap gap-x-4">
                      <span>{email.sender}</span>
                      <span className="text-muted-small">{formatDate(email.received_at)}</span>
                    </span>
                    <span className="text-warning">{UNREADABLE_WHY[email.why] ?? email.why}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {!mail && data.not_checked_by_ai > 0 && (
            <p className="text-sm">
              {data.not_checked_by_ai} jobs were not checked by the AI and are listed anyway.
            </p>
          )}
          {!mail && toCheck.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-lg font-semibold">Companies to check by hand</h2>
              <ul aria-label="Companies to check" className="space-y-1">
                {toCheck.map((company) => (
                  <li
                    key={company.company_id}
                    className="flex flex-wrap justify-between gap-3 rounded-md bg-surface px-3 py-2 text-sm"
                  >
                    <span className="font-medium">{company.company_name}</span>
                    <span className="text-warning">
                      {companyResult(company.result, company.jobs_found, company.error)}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <details
            className="rounded-lg bg-surface p-3"
            onToggle={(event) => setShowLeftOut(event.currentTarget.open)}
          >
            <summary className="cursor-pointer font-medium">Jobs left out ({leftOut})</summary>
            <div className="mt-3">{showLeftOut && <SkippedJobs runId={id} />}</div>
          </details>

          {!mail && (
            <details className="rounded-lg bg-surface p-3">
              <summary className="cursor-pointer font-medium">
                All {data.companies.length} companies
              </summary>
              <ul aria-label="Companies" className="mt-3 space-y-1">
                {data.companies.map((company) => (
                  <li
                    key={company.company_id}
                    className="flex flex-wrap justify-between gap-3 text-sm"
                  >
                    <span>{company.company_name}</span>
                    <span className={company.result === 'ok' ? 'text-muted-small' : 'text-warning'}>
                      {companyResult(company.result, company.jobs_found, company.error)}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  )
}
