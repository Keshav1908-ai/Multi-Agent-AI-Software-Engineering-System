import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../services/api'
import { isTerminal, type StreamMessage, type WorkflowDetail } from '../types/api'

export type Connection = 'connecting' | 'live' | 'polling' | 'closed'

const REFETCH_THROTTLE_MS = 400
const POLL_INTERVAL_MS = 2000

/**
 * Live workflow detail. Subscribes to the backend WebSocket stream and
 * refetches the workflow (throttled) whenever an event arrives. If the socket
 * cannot connect, it falls back to polling until the workflow finishes.
 */
export function useWorkflowLive(id: string) {
  const [detail, setDetail] = useState<WorkflowDetail>()
  const [error, setError] = useState<ApiError>()
  const [connection, setConnection] = useState<Connection>('connecting')
  const detailRef = useRef<WorkflowDetail | undefined>(undefined)
  const timer = useRef<number | undefined>(undefined)
  const inflight = useRef(false)
  const pending = useRef(false)

  const fetchNow = useCallback(async () => {
    if (inflight.current) {
      pending.current = true
      return
    }
    inflight.current = true
    try {
      const next = await api.workflow(id)
      detailRef.current = next
      setDetail(next)
      setError(undefined)
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err)))
    } finally {
      inflight.current = false
      if (pending.current) {
        pending.current = false
        void fetchNow()
      }
    }
  }, [id])

  const scheduleFetch = useCallback(() => {
    if (timer.current !== undefined) return
    timer.current = window.setTimeout(() => {
      timer.current = undefined
      void fetchNow()
    }, REFETCH_THROTTLE_MS)
  }, [fetchNow])

  useEffect(() => {
    let socket: WebSocket | undefined
    let poller: number | undefined
    let retry: number | undefined
    let attempts = 0
    let disposed = false

    const startPolling = () => {
      if (poller !== undefined) return
      setConnection('polling')
      poller = window.setInterval(() => {
        if (isTerminal(detailRef.current?.status)) {
          window.clearInterval(poller)
          poller = undefined
          setConnection('closed')
          return
        }
        void fetchNow()
      }, POLL_INTERVAL_MS)
    }

    const connect = () => {
      if (disposed || isTerminal(detailRef.current?.status)) return
      setConnection('connecting')
      try {
        socket = new WebSocket(api.streamUrl(id))
      } catch {
        startPolling()
        return
      }
      socket.onopen = () => {
        attempts = 0
        setConnection('live')
        if (poller !== undefined) {
          window.clearInterval(poller)
          poller = undefined
        }
      }
      socket.onmessage = (msg) => {
        const data = JSON.parse(msg.data as string) as StreamMessage
        if (data.type === 'ping') return
        scheduleFetch()
        if (data.type !== 'snapshot' && isTerminal(data.status.status)) {
          // Ensure the final state is fetched even if a throttle is pending.
          window.setTimeout(() => void fetchNow(), REFETCH_THROTTLE_MS + 50)
        }
      }
      socket.onclose = () => {
        if (disposed) return
        if (isTerminal(detailRef.current?.status)) {
          setConnection('closed')
          return
        }
        startPolling()
        attempts += 1
        retry = window.setTimeout(connect, Math.min(10_000, 1000 * 2 ** attempts))
      }
    }

    void fetchNow().then(() => {
      if (isTerminal(detailRef.current?.status)) setConnection('closed')
      else connect()
    })

    return () => {
      disposed = true
      socket?.close()
      if (poller !== undefined) window.clearInterval(poller)
      if (retry !== undefined) window.clearTimeout(retry)
      if (timer.current !== undefined) {
        window.clearTimeout(timer.current)
        timer.current = undefined
      }
    }
  }, [id, fetchNow, scheduleFetch])

  return { detail, error, connection, refresh: fetchNow }
}
