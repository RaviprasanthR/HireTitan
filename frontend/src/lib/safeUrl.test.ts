import { describe, expect, it } from 'vitest'
import { linkDomain, safeHttpUrl } from './safeUrl'

describe('linkDomain', () => {
  it('test_004_FR028c_shows_the_real_domain', () => {
    expect(linkDomain('https://www.acme.com/jobs/1')).toBe('acme.com')
    expect(linkDomain('https://acme.com@evil.example/x')).toBe('evil.example')
  })
  it('gives nothing for a link that is not http', () => {
    expect(linkDomain('javascript:alert(1)')).toBeUndefined()
    expect(linkDomain(null)).toBeUndefined()
  })
})

describe('safeHttpUrl', () => {
  it('keeps http and https links', () => {
    expect(safeHttpUrl('https://a.example/x')).toBe('https://a.example/x')
    expect(safeHttpUrl(' HTTP://a.example ')).toBe('HTTP://a.example')
  })
  it('drops everything else', () => {
    expect(safeHttpUrl('javascript:alert(1)')).toBeUndefined()
    expect(safeHttpUrl('data:text/html,x')).toBeUndefined()
    expect(safeHttpUrl(null)).toBeUndefined()
  })
})
