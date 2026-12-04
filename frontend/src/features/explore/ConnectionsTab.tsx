import { useState } from 'react'
import { Link } from 'react-router'
import { safeHttpUrl } from '@/lib/safeUrl'
import { ConnectionActions } from '@/features/jobs/ConnectionActions'
import {
  type Connection,
  STATUS_LABEL,
  useAllConnections,
} from '@/features/jobs/connectionsApi'
import { formatDay } from './api'

const COLUMNS = [
  'Person',
  'Role',
  'Company',
  'Job',
  'Sent',
  'Status',
  'Days since last change',
] as const
const STATUSES = Object.keys(STATUS_LABEL) as Connection['status'][]

function Person({ item }: { item: Connection }) {
  const name = item.contact?.name ?? item.contact_name
  const href = item.contact?.linkedin_url ? safeHttpUrl(item.contact.linkedin_url) : undefined
  if (!href) return <span className="font-medium">{name}</span>
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="font-medium text-link underline"
    >
      {name}
    </a>
  )
}

/** Every LinkedIn connection request recorded, across jobs, newest first (005 FR-018). Names come
 * from the person's own contacts; a deleted contact keeps the name it had (FR-020). */
export function ConnectionsTab() {
  const [status, setStatus] = useState<Connection['status'] | ''>('')
  const connections = useAllConnections(status)
  const [now] = useState(() => Date.now()) // Undo shows while it lasts at page load
  const items = connections.data ?? []

  let body
  if (connections.isPending) body = <p>Loading…</p>
  else if (connections.isError) body = <p role="alert">Could not load your connection requests.</p>
  else if (items.length === 0)
    body = (
      <p className="text-muted-small">
        {status ? 'No connection requests with that status.' : 'No connection requests recorded yet.'}
      </p>
    )
  else
    body = (
      <div className="ht-table-scroll overflow-x-auto md:rounded-lg md:bg-surface">
        <table
          role="table"
          aria-label="Connection requests"
          className="ht-table-cards w-full text-left text-sm"
        >
          <thead role="rowgroup" className="ht-thead">
            <tr role="row">
              {COLUMNS.map((name) => (
                <th role="columnheader" key={name} scope="col" className="px-3 py-3">
                  {name}
                </th>
              ))}
              <th role="columnheader" scope="col" aria-label="Actions" className="px-3 py-2" />
            </tr>
          </thead>
          <tbody role="rowgroup">
            {items.map((item) => (
              <tr role="row" key={item.id} className="ht-row border-t border-divider align-top">
                <td role="cell" className="px-3 py-2">
                  <Person item={item} />
                </td>
                <td role="cell" data-label="Role" className="px-3 py-2">
                  {item.contact?.role ?? ''}
                </td>
                <td role="cell" data-label="Company" className="px-3 py-2">
                  {item.job.company}
                </td>
                <td role="cell" data-label="Job" className="px-3 py-2">
                  <Link
                    to={`/jobs/${item.job.ref.replace(/^job:/, '')}`}
                    className="text-link underline"
                  >
                    {item.job.title}
                  </Link>
                </td>
                <td role="cell" data-label="Sent" className="px-3 py-2">
                  <span className="ht-figure">{formatDay(item.sent_on)}</span>
                </td>
                <td role="cell" data-label="Status" className="px-3 py-2">
                  {STATUS_LABEL[item.status]}
                </td>
                <td role="cell" data-label="Days since last change" className="px-3 py-2">
                  <span className="ht-figure" title={`Last change ${item.last_change_on}`}>
                    {item.days_since_change}
                  </span>
                </td>
                <td role="cell" className="px-3 py-2">
                  <ConnectionActions item={item} now={now} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )

  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm">
        Status
        <select
          aria-label="Status"
          className="rounded-lg border border-slate bg-background px-2 py-1 text-sm"
          value={status}
          onChange={(e) => setStatus(e.target.value as Connection['status'] | '')}
        >
          <option value="">All</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
      </label>
      {body}
    </div>
  )
}
