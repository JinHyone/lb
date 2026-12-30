import { useEffect, useState, useRef } from 'react'
import { request } from './api'

export function useResource<T>(path: string | null, revision = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const previousPath = useRef<string | null>(null)
  useEffect(() => {
    if (!path) { previousPath.current = null; setData(null); setError(''); setLoading(false); return }
    const controller = new AbortController()
    if (previousPath.current !== path) {
      previousPath.current = path; setData(null); setLoading(true)
    }
    setError('')
    request<T>(path, { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setData(value)
    }).catch(e => {
      if (!controller.signal.aborted) setError(e.message || '조회 실패')
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [path, revision])
  return { data, error, loading }
}
