export function candidateProgramPath(code: string): string {
  return `/candidate?${new URLSearchParams({ program: code })}`
}

export function safeAuthNext(value: string | null): string {
  if (value === '/staff') return value
  if (!value) return '/candidate'
  try {
    const url = new URL(value, 'http://candidate.local')
    if (url.origin !== 'http://candidate.local' || url.pathname !== '/candidate' || url.hash) return '/candidate'
    if (!url.search) return '/candidate'
    const code = url.searchParams.get('program')
    if (url.searchParams.size !== 1 || !code || !/^[A-Za-z0-9-]{1,80}$/.test(code)) return '/candidate'
    return candidateProgramPath(code)
  } catch {
    return '/candidate'
  }
}
