import { useState } from 'react'
import type { components } from '@/api/schema'
import { Button } from '@/components/ui/button'
import { ConnectButton, Disconnect, GMAIL_GUIDE } from './gmailActions'

type Accounts = components['schemas']['ConnectionModel']['accounts']

/**
 * The two Gmail accounts (005 FR-021..FR-026). LinkedIn mail is read from the job-search account
 * unless the person connects a different one; each account is connected and disconnected on its
 * own, and one that needs reconnecting says so without hiding the other.
 */
export function MailAccounts({ accounts }: { accounts: Accounts }) {
  const [different, setDifferent] = useState(false)
  const [added, setAdded] = useState(false)
  const [revokeFailed, setRevokeFailed] = useState(false)
  const job = accounts.find((a) => a.role === 'job_search')
  const linkedin = accounts.find((a) => a.role === 'linkedin')
  if (!job || !linkedin) return null

  return (
    <section aria-label="Gmail accounts" className="space-y-3">
      <h3 className="font-medium">Gmail accounts</h3>
      <ul className="space-y-3 text-sm">
        <li className="space-y-1">
          <p className="font-medium">Job-search account</p>
          <p>{job.state === 'not_connected' ? 'Not connected' : job.address}</p>
          {job.state === 'needs_reconnect' && (
            <p role="alert" className="text-danger">
              The job-search account needs reconnecting. Use Reconnect Gmail above.
            </p>
          )}
        </li>
        <li className="space-y-2">
          <p className="font-medium">LinkedIn account</p>
          {linkedin.state === 'same_as_job_search' ? (
            <>
              <p>Same as job-search account</p>
              {!different && (
                <Button type="button" variant="outline" size="xs" onClick={() => setDifferent(true)}>
                  Use a different account
                </Button>
              )}
              {different && (
                <ol aria-label="LinkedIn account steps" className="ht-steps">
                  <li className={`ht-step ht-step-${added ? 'done' : 'current'}`}>
                    <span className={`ht-step-marker ht-step-marker-${added ? 'done' : 'current'}`} aria-hidden="true">
                      {added ? '✓' : 1}
                    </span>
                    <div className="min-w-0 flex-1 space-y-2">
                      <h4 className="font-medium">Allow the account in Google</h4>
                      <p className="text-muted-small">
                        The LinkedIn account uses the same Google client you already saved, so you
                        do not enter a client ID or secret again. Google only needs to know this
                        Gmail address is allowed:
                      </p>
                      <ol className="list-decimal space-y-1 pl-5 text-muted-small">
                        <li>
                          <a
                            href="https://console.cloud.google.com/apis/credentials/consent"
                            target="_blank"
                            rel="noreferrer"
                            className="text-link underline"
                          >
                            Open the Google consent screen
                          </a>{' '}
                          and pick the same project you used for the job-search account. Sign in to
                          Google Cloud as the account that owns that project, not as the LinkedIn
                          Gmail (the project is yours; the LinkedIn Gmail only needs permission to
                          use it).
                        </li>
                        <li>
                          Open <strong>Audience</strong> (older pages call it{' '}
                          <strong>OAuth consent screen</strong>, then <strong>Test users</strong>).
                        </li>
                        <li>
                          Under <strong>Test users</strong>, click <strong>Add users</strong>, type
                          the LinkedIn Gmail address and click <strong>Save</strong>.
                        </li>
                        <li>Come back here and click &ldquo;I have added it&rdquo;.</li>
                      </ol>
                      <p className="text-muted-small">
                        <a
                          href={`${GMAIL_GUIDE}#a-second-gmail-account-for-linkedin`}
                          target="_blank"
                          rel="noreferrer"
                          className="text-link underline"
                        >
                          Read the setup guide
                        </a>
                      </p>
                      {!added && (
                        <div className="flex flex-wrap gap-3">
                          <Button type="button" size="xs" onClick={() => setAdded(true)}>
                            I have added it
                          </Button>
                          <Button type="button" variant="cancel" size="xs" onClick={() => setDifferent(false)}>
                            Cancel
                          </Button>
                        </div>
                      )}
                    </div>
                  </li>
                  <li className={`ht-step ht-step-${added ? 'current' : 'waiting'}`}>
                    <span className={`ht-step-marker ht-step-marker-${added ? 'current' : 'waiting'}`} aria-hidden="true">
                      2
                    </span>
                    <div className="min-w-0 flex-1 space-y-2">
                      <h4 className="font-medium">Sign in with it</h4>
                      {added ? (
                        <>
                          <ol className="list-decimal space-y-1 pl-5 text-muted-small">
                            <li>
                              Click the button below. In Google, choose the{' '}
                              <strong>LinkedIn Gmail account</strong>, not the job-search one.
                            </li>
                            <li>
                              Google says &ldquo;Google hasn&apos;t verified this app&rdquo;. That
                              is expected for your own client: click <strong>Advanced</strong>, then{' '}
                              <strong>Go to … (unsafe)</strong>.
                            </li>
                            <li>
                              Allow <strong>read-only</strong> access to Gmail. You come back to
                              this page.
                            </li>
                          </ol>
                          <p className="text-muted-small">
                            If Google says &ldquo;Access blocked&rdquo;, the address is not on the
                            test-user list yet: go back to step 1.
                          </p>
                          <div className="flex flex-wrap gap-3">
                            <ConnectButton label="Connect LinkedIn account" role="linkedin" />
                            <Button type="button" variant="cancel" onClick={() => setDifferent(false)}>
                              Cancel
                            </Button>
                          </div>
                        </>
                      ) : (
                        <p className="text-muted-small">Waits for step 1</p>
                      )}
                    </div>
                  </li>
                </ol>
              )}
            </>
          ) : (
            <>
              <p>{linkedin.address}</p>
              {linkedin.state === 'needs_reconnect' && (
                <div className="space-y-2">
                  <p role="alert" className="text-danger">
                    The LinkedIn account needs reconnecting.{' '}
                    {linkedin.last_error ?? 'Gmail access has ended.'}
                  </p>
                  <ConnectButton label="Reconnect LinkedIn account" role="linkedin" />
                </div>
              )}
              <Disconnect role="linkedin" onDone={(revoked) => setRevokeFailed(!revoked)} />
            </>
          )}
          {revokeFailed && linkedin.state === 'same_as_job_search' && (
            <p role="alert" className="text-danger">
              The LinkedIn account is disconnected here, but Google could not be reached to take
              the access back. Remove the app at myaccount.google.com/permissions to be sure.
            </p>
          )}
        </li>
      </ul>
    </section>
  )
}
