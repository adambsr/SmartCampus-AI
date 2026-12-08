import { useEffect, useState } from 'react'
import { appointmentError, appointmentPageSize } from '../../services/api/appointments'

type Loader<T> = (offset: number, signal: AbortSignal) => Promise<{ data: { items: T[] } }>

export function useAppointmentPage<T>(load: Loader<T>, refresh = 0) {
  const [offset, setOffset] = useState(0)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ key: string; items: T[]; error: string } | null>(null)
  const key = `${offset}-${attempt}-${refresh}`
  const current = result?.key === key ? result : null

  useEffect(() => {
    const controller = new AbortController()
    load(offset, controller.signal).then(({ data }) => {
      if (!controller.signal.aborted) setResult({ key, items: data.items, error: '' })
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setResult({ key, items: [], error: appointmentError(error, 'Chargement impossible. Réessayez.') })
      }
    })
    return () => controller.abort()
  }, [key, load, offset])

  return {
    items: current?.items.slice(0, appointmentPageSize) ?? [],
    loading: !current,
    error: current?.error ?? '',
    hasPrevious: offset > 0,
    hasNext: (current?.items.length ?? 0) > appointmentPageSize,
    previous: () => setOffset((value) => Math.max(0, value - appointmentPageSize)),
    next: () => setOffset((value) => value + appointmentPageSize),
    retry: () => setAttempt((value) => value + 1),
    reloadFirst: () => {
      setOffset(0)
      setAttempt((value) => value + 1)
    },
  }
}
