import { useEffect, useRef } from 'react'
import { MikasaAvatar } from './MikasaAvatar'

/** A message from Mikasa in the chat, for the app's own questions and choices (no AI call). */
export function MikasaSays({
  label,
  children,
}: {
  label?: string
  children: React.ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // the chip just answered is gone, so focus fell to the page: bring it to the next question,
    // which also has a screen reader read it out (never steals focus from anything else)
    const lost = document.activeElement === null || document.activeElement === document.body
    if (label && lost) ref.current?.focus()
  }, [label])
  return (
    <div
      ref={ref}
      className="mikasa-rise flex items-end gap-2 focus:outline-none"
      aria-label={label}
      role={label ? 'group' : undefined}
      tabIndex={label ? -1 : undefined}
    >
      <MikasaAvatar />
      <div className="min-w-0 max-w-[85%] rounded-2xl rounded-bl-md border border-hairline bg-background px-3 py-2 text-sm">
        {children}
      </div>
    </div>
  )
}

/** A reply chip inside a Mikasa message. */
export const chip =
  'flex items-center gap-1.5 rounded-full border border-slate bg-transparent px-3 py-1.5 text-xs transition-colors duration-[var(--ht-dur-fast)] hover:border-primary hover:bg-accent-tint disabled:pointer-events-none disabled:opacity-50'

/** What the person answered, shown as their own message. */
export function PersonSays({ children }: { children: React.ReactNode }) {
  return (
    <div className="mikasa-rise ml-10 self-end whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary px-3 py-2 text-sm text-primary-foreground">
      {children}
    </div>
  )
}
