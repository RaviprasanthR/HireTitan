import { cn } from '@/lib/utils'

/** The Climb logo, animated once on load (the C rolls in, the L and the arrow draw, the I drops).
 *  The app name is in the picture, so it carries the alt text. The picture has room above and
 *  below for the drop, so it pulls into the bar's padding to keep the bar slim. */
export function AppName({ className }: { className?: string }) {
  return (
    <span className="inline-flex items-center">
      <img
        src="/climb-logo-animated.svg"
        alt="Climb"
        className={cn('-my-2 h-12 w-auto', className)}
      />
    </span>
  )
}
