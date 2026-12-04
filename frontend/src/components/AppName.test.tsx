import { render, screen } from '@testing-library/react'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { AppName } from './AppName'

describe('AppName', () => {
  it('shows the app name once', () => {
    render(<AppName />)

    expect(screen.getAllByText('Climb')).toHaveLength(1)
  })

  it('shows the logo (a pin with a tie) before the name, hidden from screen readers', () => {
    const { container } = render(<AppName />)

    const logo = container.querySelector('svg[data-logo]')
    expect(logo).not.toBeNull()
    expect(logo).toHaveAttribute('aria-hidden', 'true')
    expect(container.firstElementChild?.firstElementChild).toBe(logo?.closest('.ht-logo-3d'))
  })

  it('test_FR003_logo_is_flat_accent', () => {
    const { container } = render(<AppName />)

    const logo = container.querySelector('svg[data-logo]')
    expect(logo?.querySelector('linearGradient')).toBeNull()
    expect(logo?.querySelector('path')).toHaveAttribute('fill', 'var(--ht-accent)')
  })

  it('test_FR003_wordmark_is_solid_text', () => {
    render(<AppName />)

    expect(screen.getByText('Climb')).toHaveClass('ht-wordmark')
  })

  it('the tab shows the logo as its icon', () => {
    const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8')

    expect(html).toContain('href="/favicon.svg"')
    expect(existsSync(resolve(process.cwd(), 'public/favicon.svg'))).toBe(true)
  })
})

describe('brand.css', () => {
  it('test_FR003_logo_has_no_glow_and_the_name_is_coloured_only_on_hover', () => {
    const css = readFileSync(resolve(process.cwd(), 'src/theme/brand.css'), 'utf8')
    expect(css).not.toMatch(/drop-shadow|box-shadow|text-shadow/)
    // the colour sweep through the name exists only inside the no-reduced-motion block
    const sweep = css.slice(css.indexOf('Hovering the name'))
    expect(sweep).toContain('prefers-reduced-motion: no-preference')
    expect(css.slice(0, css.indexOf('Hovering the name'))).not.toMatch(/gradient\(/)
  })

  it('test_FR002_favicon_is_the_flat_climb_mark', () => {
    const svg = readFileSync(resolve(process.cwd(), 'public/favicon.svg'), 'utf8').toLowerCase()
    expect(svg).not.toContain('gradient')
    expect(svg).toContain('#0e1b33') // the navy C of the Climb logo
  })
})
