/** Where a job came from or how the person applied, as one coloured tag (004 FR-017a). The name
 * is always written: colour never carries the meaning alone. */
const LABELS: Record<string, [string, string]> = {
  linkedin: ['LinkedIn', 'linkedin'],
  wellfound: ['Wellfound', 'wellfound'],
  indeed: ['Indeed', 'indeed'],
  naukri: ['Naukri', 'naukri'],
  other_site: ['Job site', 'other-site'],
  company_site: ['Company site', 'company-site'],
  email_alert: ['Email alert', 'email-alert'],
  email: ['Email', 'email'],
  pasted: ['Added by you', 'pasted'],
  search: ['HireTitan search', 'search'],
}

export function SourceTag({ tag }: { tag: string }) {
  const [label, css] = LABELS[tag] ?? ['HireTitan search', 'search']
  return <span className={`ht-pill ht-source-${css}`}>{label}</span>
}
