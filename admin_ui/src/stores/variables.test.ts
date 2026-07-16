// Unit tests for the variables store (Req 9.1, 9.2, 9.3, 9.4, 9.5, 9.7, 9.9, 9.10).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

describe('variables store', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    vi.resetModules()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loadVariables: populates the store and clears revealedValues', async () => {
    const data = [
      { id: 'v1', key: 'PORT', value: '3000', secret_flag: false },
      { id: 'v2', key: 'API_KEY', value: null, secret_flag: true },
    ]
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )

    const { variables, revealedValues, loadVariables } = await import('./variables')
    revealedValues.set(new Map([['stale', 'leftover']]))

    await loadVariables('p1', 'e1')

    expect(get(variables)).toEqual([
      { id: 'v1', key: 'PORT', value: '3000', secretFlag: false },
      { id: 'v2', key: 'API_KEY', value: null, secretFlag: true },
    ])
    expect(get(revealedValues)).toEqual(new Map())
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/environments/e1/variables',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    )
  })

  it('loadVariables: reloading the same (projectId, environmentId) pair still clears revealedValues', async () => {
    const data = [{ id: 'v2', key: 'API_KEY', value: null, secret_flag: true }]
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )

    const { revealedValues, loadVariables } = await import('./variables')

    await loadVariables('p1', 'e1')
    revealedValues.update((m) => new Map(m).set('v2', 'sk-secret'))
    expect(get(revealedValues).get('v2')).toBe('sk-secret')

    await loadVariables('p1', 'e1')

    expect(get(revealedValues)).toEqual(new Map())
  })

  it('loadVariables: switching to a different environment/project pair also clears revealedValues', async () => {
    const data1 = [{ id: 'v1', key: 'A', value: null, secret_flag: true }]
    const data2 = [{ id: 'v3', key: 'B', value: null, secret_flag: true }]
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(data1), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(data2), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )

    const { revealedValues, loadVariables } = await import('./variables')

    await loadVariables('p1', 'e1')
    revealedValues.update((m) => new Map(m).set('v1', 'plain'))

    await loadVariables('p2', 'e2')

    expect(get(revealedValues)).toEqual(new Map())
  })

  it('revealVariable: on success populates revealedValues for that id only', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ value: 'sk-live-123' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { revealedValues, revealVariable } = await import('./variables')
    revealedValues.set(new Map([['other', 'already-revealed']]))

    await revealVariable('v2')

    expect(get(revealedValues)).toEqual(
      new Map([
        ['other', 'already-revealed'],
        ['v2', 'sk-live-123'],
      ]),
    )
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/variables/v2/reveal',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
  })

  it('revealVariable: on failure leaves revealedValues untouched and propagates the ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Decryption failed' }), {
        status: 500,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { revealedValues, revealVariable } = await import('./variables')
    const initial = new Map([['other', 'already-revealed']])
    revealedValues.set(initial)

    await expect(revealVariable('v2')).rejects.toMatchObject({ status: 500, message: 'Decryption failed' })
    expect(get(revealedValues)).toEqual(initial)
  })

  it('createVariable: on success appends the confirmed Variable to the store', async () => {
    const created = { id: 'v4', key: 'DEBUG', value: 'true', secret_flag: false }
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(created), { status: 201, headers: { 'Content-Type': 'application/json' } }),
    )

    const { variables, createVariable } = await import('./variables')
    variables.set([{ id: 'v1', key: 'PORT', value: '3000', secretFlag: false }])

    const result = await createVariable('e1', 'DEBUG', 'true', false)

    expect(result).toEqual({ id: 'v4', key: 'DEBUG', value: 'true', secretFlag: false })
    expect(get(variables)).toEqual([
      { id: 'v1', key: 'PORT', value: '3000', secretFlag: false },
      { id: 'v4', key: 'DEBUG', value: 'true', secretFlag: false },
    ])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/environments/e1/variables',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({ key: 'DEBUG', value: 'true', secret_flag: false }),
      }),
    )
  })

  it('createVariable: on failure does not mutate the store and rethrows the ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ field: 'key', message: 'Key already exists' }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { variables, createVariable } = await import('./variables')
    const initial = [{ id: 'v1', key: 'PORT', value: '3000', secretFlag: false }]
    variables.set(initial)

    await expect(createVariable('e1', 'PORT', '4000', false)).rejects.toMatchObject({
      status: 422,
      field: 'key',
      message: 'Key already exists',
    })
    expect(get(variables)).toEqual(initial)
  })

  it('updateVariable: on success replaces the Variable and clears its revealed entry', async () => {
    const updated = { id: 'v2', key: 'API_KEY', value: null, secret_flag: true }
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(updated), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )

    const { variables, revealedValues, updateVariable } = await import('./variables')
    variables.set([
      { id: 'v1', key: 'PORT', value: '3000', secretFlag: false },
      { id: 'v2', key: 'API_KEY', value: null, secretFlag: true },
    ])
    revealedValues.set(new Map([['v2', 'old-plaintext']]))

    const result = await updateVariable('v2', 'new-secret', true)

    expect(result).toEqual({ id: 'v2', key: 'API_KEY', value: null, secretFlag: true })
    expect(get(variables)).toEqual([
      { id: 'v1', key: 'PORT', value: '3000', secretFlag: false },
      { id: 'v2', key: 'API_KEY', value: null, secretFlag: true },
    ])
    expect(get(revealedValues).has('v2')).toBe(false)
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/variables/v2',
      expect.objectContaining({
        method: 'PUT',
        credentials: 'include',
        body: JSON.stringify({ value: 'new-secret', secret_flag: true }),
      }),
    )
  })

  it('updateVariable: on failure does not mutate variables or revealedValues and rethrows the ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ field: 'value', message: 'Value cannot be empty' }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { variables, revealedValues, updateVariable } = await import('./variables')
    const initialVars = [{ id: 'v2', key: 'API_KEY', value: null, secretFlag: true }]
    const initialRevealed = new Map([['v2', 'old-plaintext']])
    variables.set(initialVars)
    revealedValues.set(initialRevealed)

    await expect(updateVariable('v2', '', true)).rejects.toMatchObject({
      status: 422,
      field: 'value',
      message: 'Value cannot be empty',
    })
    expect(get(variables)).toEqual(initialVars)
    expect(get(revealedValues)).toEqual(initialRevealed)
  })

  it('deleteVariable: on success removes the Variable from both variables and revealedValues', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))

    const { variables, revealedValues, deleteVariable } = await import('./variables')
    variables.set([
      { id: 'v1', key: 'PORT', value: '3000', secretFlag: false },
      { id: 'v2', key: 'API_KEY', value: null, secretFlag: true },
    ])
    revealedValues.set(new Map([['v2', 'sk-secret']]))

    await deleteVariable('v2')

    expect(get(variables)).toEqual([{ id: 'v1', key: 'PORT', value: '3000', secretFlag: false }])
    expect(get(revealedValues).has('v2')).toBe(false)
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/variables/v2',
      expect.objectContaining({ method: 'DELETE', credentials: 'include' }),
    )
  })

  it('deleteVariable: on failure leaves variables and revealedValues untouched and rethrows the ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Cannot delete variable' }), {
        status: 500,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { variables, revealedValues, deleteVariable } = await import('./variables')
    const initialVars = [{ id: 'v2', key: 'API_KEY', value: null, secretFlag: true }]
    const initialRevealed = new Map([['v2', 'sk-secret']])
    variables.set(initialVars)
    revealedValues.set(initialRevealed)

    await expect(deleteVariable('v2')).rejects.toMatchObject({ status: 500, message: 'Cannot delete variable' })
    expect(get(variables)).toEqual(initialVars)
    expect(get(revealedValues)).toEqual(initialRevealed)
  })
})
