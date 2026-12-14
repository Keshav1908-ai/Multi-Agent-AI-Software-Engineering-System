import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../services/api'

export interface Resource<T> {
  data: T | undefined
  error: ApiError | undefined
  loading: boolean
  reload: () => void
}

/**
 * Fetch data and refetch whenever `key` changes. Previous data stays visible
 * while a refetch is in flight so live views do not flicker.
 */
export function useResource<T>(fetcher: () => Promise<T>, key: unknown[], enabled = true): Resource<T> {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<ApiError>()
  const [loading, setLoading] = useState(enabled)
  const [nonce, setNonce] = useState(0)
  const fetcherRef = useRef(fetcher)
  fetcherRef.current = fetcher

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    setLoading(true)
    fetcherRef
      .current()
      .then((value) => {
        if (!cancelled) {
          setData(value)
          setError(undefined)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err)))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...key, nonce, enabled])

  const reload = useCallback(() => setNonce((n) => n + 1), [])
  return { data, error, loading, reload }
}
