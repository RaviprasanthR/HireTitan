import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { forgetMikasa, prepareMikasa } from './prepared'
import { GREETING_DELAY_MS, GREETING_SHOW_MS, GREETING_TYPING_MS, MikasaDock } from './MikasaDock'

const greet = () => act(() => vi.advanceTimersByTime(GREETING_DELAY_MS))
const typed = () => act(() => vi.advanceTimersByTime(GREETING_TYPING_MS))

function show() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response('null', { headers: { 'Content-Type': 'application/json' } })),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <MikasaDock />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('MikasaDock greeting', () => {
  beforeEach(() => {
    sessionStorage.clear()
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('asks if you need help a moment after the page opens, without taking the focus', () => {
    show()
    expect(screen.queryByTestId('mikasa-greeting')).toBeNull()
    greet()
    const bubble = screen.getByTestId('mikasa-greeting')
    // she types for a moment first, hopping to catch the eye, then the words arrive
    expect(bubble.querySelector('.mikasa-dot')).not.toBeNull()
    expect(bubble).not.toHaveTextContent('Need a hand')
    expect(document.querySelector('.ht-mikasa-hop')).not.toBeNull()
    typed()
    expect(bubble).toHaveTextContent('Need a hand with your job search?')
    expect(bubble).toHaveClass('ht-greeting-in')
    // no buttons (Ravi, 2026-11-26), in the contrasting Mikasa fill
    expect(bubble.querySelector('button')).toBeNull()
    expect(bubble).toHaveClass('ht-gradient-fill', 'text-primary-foreground')
    expect(document.activeElement).toBe(document.body)
  })

  it('announces the greeting through a live region that was mounted before the words', () => {
    show()
    const live = screen.getByRole('status')
    expect(live).toHaveTextContent('')
    greet()
    typed()
    expect(live).toHaveTextContent('Need a hand with your job search?')
    expect(screen.getByTestId('mikasa-greeting')).toHaveAttribute('aria-hidden', 'true')
  })

  it('a click on the bubble opens the chat and the bubble goes', () => {
    show()
    greet()
    typed()
    fireEvent.click(screen.getByTestId('mikasa-greeting'))
    expect(screen.getByRole('complementary', { name: 'Mikasa' })).toBeInTheDocument()
    expect(screen.queryByTestId('mikasa-greeting')).toBeNull()
  })

  it('left alone, the bubble fades out by itself and stays away for the rest of the visit', () => {
    show()
    greet()
    typed()
    act(() => vi.advanceTimersByTime(GREETING_SHOW_MS))
    expect(screen.getByTestId('mikasa-greeting')).toHaveClass('ht-greeting-out')
    act(() => vi.advanceTimersByTime(300))
    expect(screen.queryByTestId('mikasa-greeting')).toBeNull()
    expect(sessionStorage.getItem('ht-mikasa-greeted')).toBe('1')
  })

  it('closing the chat again does not bring the bubble back', () => {
    show()
    greet()
    typed()
    fireEvent.click(screen.getByTestId('mikasa-greeting'))
    fireEvent.click(screen.getByRole('button', { name: /close/i }))
    expect(screen.queryByTestId('mikasa-greeting')).toBeNull()
  })

  it('opening the chat moves focus into it', () => {
    show()
    fireEvent.click(screen.getByRole('button', { name: 'Mikasa' }))
    expect(document.activeElement).toBe(screen.getByRole('heading', { name: 'Mikasa' }))
  })

  it('opening the chat from the button first means no greeting later', () => {
    show()
    fireEvent.click(screen.getByRole('button', { name: 'Mikasa' }))
    act(() => vi.advanceTimersByTime(GREETING_DELAY_MS))
    expect(screen.queryByTestId('mikasa-greeting')).toBeNull()
  })
})

describe('MikasaDock prepared request (005 FR-014)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('opens the chat and sends a request a Home notice prepared, once', async () => {
    const turns: string[] = []
    const json = (body: unknown) =>
      new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes('/assistant/status')) return json({ available: true, reason: null })
        if (url.includes('/turns') && init?.method === 'POST') {
          turns.push(String(init.body))
          return new Response('event: done\ndata: {"text":"ok"}\n\n', {
            headers: { 'Content-Type': 'text/event-stream' },
          })
        }
        if (init?.method === 'POST') return json({ id: 'conv1' })
        return json([])
      }),
    )
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <MikasaDock />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    act(() => prepareMikasa({ text: 'Write a LinkedIn message to Dana Fernandes.' }))

    expect(await screen.findByRole('complementary', { name: 'Mikasa' })).toBeInTheDocument()
    await vi.waitFor(() => expect(turns).toHaveLength(1))
    expect(turns[0]).toContain('Write a LinkedIn message to Dana Fernandes.')
  })
})

describe('MikasaDock reset (delete all my data)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('closes the chat when her data is wiped, so no old conversation stays on screen', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('[]', { headers: { 'Content-Type': 'application/json' } })),
    )
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <MikasaDock />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Mikasa' }))
    expect(await screen.findByRole('complementary', { name: 'Mikasa' })).toBeInTheDocument()

    act(() => forgetMikasa())

    expect(screen.queryByRole('complementary', { name: 'Mikasa' })).toBeNull()
  })
})
