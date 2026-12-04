import { render, screen } from '@testing-library/react'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { AppName } from './AppName'

describe('AppName', () => {
  it('shows the animated Climb logo, named for screen readers', () => {
    render(<AppName />)

    expect(screen.getByRole('img', { name: 'Climb' })).toHaveAttribute(
      'src',
      '/climb-logo-animated.svg',
    )
  })

  it('ships the logo and the favicon', () => {
    for (const file of ['climb-logo-animated.svg', 'favicon.svg']) {
      expect(existsSync(resolve(process.cwd(), 'public', file))).toBe(true)
    }
    const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8')
    expect(html).toContain('href="/favicon.svg"')
  })

  it('test_FR002_favicon_is_the_flat_climb_mark', () => {
    const svg = readFileSync(resolve(process.cwd(), 'public/favicon.svg'), 'utf8').toLowerCase()
    expect(svg).not.toContain('gradient')
    expect(svg).toContain('#a99ce6') // the accent
  })

  it('the logo files use the theme colours, not the original navy', () => {
    const svg = readFileSync(resolve(process.cwd(), 'public/climb-logo-animated.svg'), 'utf8')
    expect(svg.toLowerCase()).toContain('#e6e8ec')
    expect(svg.toLowerCase()).not.toContain('#0e1b33')
  })

  it('test_FR003_the_brand_has_no_glow_and_no_gradient', () => {
    const css = readFileSync(resolve(process.cwd(), 'src/theme/brand.css'), 'utf8')
    expect(css).not.toMatch(/drop-shadow|box-shadow|text-shadow|gradient\(/)
  })
})
