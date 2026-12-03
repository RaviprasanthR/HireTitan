/** A request prepared elsewhere in the app (a Home notice) that opens Mikasa and is sent as the
 * person's first words, so they only read her answer (005 FR-014). Nothing is sent to anyone but
 * Mikasa herself, and every draft she writes is still only a draft. */
export const PREPARE_EVENT = "mikasa:prepare";

export type PreparedRequest = { text: string };

export function prepareMikasa(request: PreparedRequest) {
  window.dispatchEvent(
    new CustomEvent<PreparedRequest>(PREPARE_EVENT, { detail: request }),
  );
}

/** "Delete all my data" wipes what Mikasa knew: the browser forgets her conversation and the
 * dock closes her chat, so nothing from before the wipe stays on screen. */
export const RESET_EVENT = 'mikasa:reset'
const CONVERSATION_KEY = 'mikasa.conversation' // the same key MikasaPanel remembers it under

export function forgetMikasa() {
  try {
    localStorage.removeItem(CONVERSATION_KEY)
  } catch {
    // private browsing: nothing was remembered
  }
  window.dispatchEvent(new Event(RESET_EVENT))
}
