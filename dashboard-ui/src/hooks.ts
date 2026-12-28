import { useEffect, useState } from 'react'
import { request } from './api'

export function useResource<T>(path: string | null, revision = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  useEffect(() => {
    if (!path) { setData(null); setError(''); setLoading(false); return }
    const controller = new AbortController()
    setData(null); setError(''); setLoading(true)
    request<T>(path, { signal: controller.signal }).then(setData).catch(e => {
      if (!controller.signal.aborted) setError(e.message || '조회 실패')
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [path, revision])
  return { data, error, loading }
}
