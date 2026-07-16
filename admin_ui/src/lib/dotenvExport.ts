// Builds a decrypted Dotenv_Export string for an Environment by composing
// the existing Variable Admin_API endpoints (task 21.6, Req 10.2).
//
// There is no dedicated `GET /admin/api/environments/{id}/export`
// endpoint implemented in the backend, so this achieves the same outcome
// client-side: load the current Variable list fresh, then decrypt any
// Secret_Variable via the existing per-Variable reveal endpoint, and join
// everything as `KEY=VALUE` lines — matching the External_API's
// `export_variables` formatting (`\n`-joined, no trailing newline, empty
// string when there are no Variables).
import { get } from 'svelte/store'
import { loadVariables, revealVariable, revealedValues, variables } from '../stores/variables'

/**
 * Loads the current Variable list for `(projectId, environmentId)` and
 * returns a decrypted `.env`-format export string.
 *
 * Always calls `loadVariables` first to guarantee the Variable list is
 * current (per Req 10.2's "retrieve ... from the Admin_API" spirit), then
 * reveals each Secret_Variable's Plaintext_Value fresh via
 * `revealVariable` rather than trusting any previously-revealed value.
 * Returns an empty string when the Environment contains zero Variables.
 */
export async function buildDotenvExport(projectId: string, environmentId: string): Promise<string> {
  await loadVariables(projectId, environmentId)
  const currentVariables = get(variables)

  const lines: string[] = []
  for (const variable of currentVariables) {
    let value: string
    if (variable.secretFlag) {
      await revealVariable(variable.id)
      value = get(revealedValues).get(variable.id) ?? ''
    } else {
      value = variable.value ?? ''
    }
    lines.push(`${variable.key}=${value}`)
  }

  return lines.join('\n')
}
