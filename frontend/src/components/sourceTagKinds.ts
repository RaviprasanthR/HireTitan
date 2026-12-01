/** The tag for one source of a job (the job page lists each source). */
export function tagOfSourceKind(kind: string): string {
  if (kind === 'email_alert') return 'email_alert'
  if (kind === 'paste' || kind === 'pasted_link') return 'pasted'
  if (kind === 'email_confirmation') return 'other_site'
  return 'search'
}
