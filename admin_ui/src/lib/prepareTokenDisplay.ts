// Extracted "prepare a CreatedToken for display" step used by
// TokenList's `attemptShowDisplay` (task 21.7, Req 11.4).
//
// In normal operation this is just an identity function — nothing about
// displaying a token value as a string prop is expected to throw. It's
// pulled into its own module so tests can mock it to throw on a given
// call, simulating the "Admin_UI fails to render the one-time token
// display" case in a way that's actually exercisable from a component
// test, without needing a literal Svelte render exception (which Svelte 5
// has no built-in boundary primitive to catch from a plain parent
// component, and which this codebase doesn't otherwise rely on).
import type { CreatedToken } from '../stores/tokens'

export function prepareTokenDisplay(token: CreatedToken): CreatedToken {
  return token
}
