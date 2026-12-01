import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SourceTag } from './SourceTag'
import { tagOfSourceKind } from './sourceTagKinds'

describe('SourceTag', () => {
  it('test_004_FR017a_each_source_has_its_own_colour_and_name', () => {
    const { rerender } = render(<SourceTag tag="linkedin" />)
    expect(screen.getByText('LinkedIn')).toHaveClass('ht-source-linkedin')
    rerender(<SourceTag tag="company_site" />)
    expect(screen.getByText('Company site')).toHaveClass('ht-source-company-site')
    rerender(<SourceTag tag="something-new" />)
    expect(screen.getByText('HireTitan search')).toHaveClass('ht-source-search')
  })

  it('test_004_FR017a_job_page_sources_map_to_tags', () => {
    expect(tagOfSourceKind('email_alert')).toBe('email_alert')
    expect(tagOfSourceKind('paste')).toBe('pasted')
    expect(tagOfSourceKind('company_board')).toBe('search')
  })
})
