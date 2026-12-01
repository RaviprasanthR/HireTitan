/** The URL when it is http(s), else undefined, so a stored `javascript:` link renders inert. */
export function safeHttpUrl(url: string | null | undefined): string | undefined {
  const u = url?.trim()
  return u && /^https?:\/\//i.test(u) ? u : undefined
}

/** Where a link really goes, for showing beside it (004 FR-028c): `careers.acme.com`. */
export function linkDomain(url: string | null | undefined): string | undefined {
  const safe = safeHttpUrl(url)
  if (!safe) return undefined
  try {
    return new URL(safe).hostname.replace(/^www\./, '')
  } catch {
    return undefined
  }
}
