import { useCallback, useEffect, useRef, useState } from 'react'
import { call, desktop } from './api'
import { pending } from './ai'
import { active, clipKey, defaults, message, type Clip, type Snapshot } from './model'

export function usePreference(key: string, fallback: string) {
  const [value, set] = useState(() => {
    try {
      return localStorage.getItem(key) ?? fallback
    } catch {
      return fallback
    }
  })
  function change(next: string) {
    set(next)
    try {
      localStorage.setItem(key, next)
    } catch {
      /* Keep the session usable in a restricted webview. */
    }
  }
  return [value, change] as const
}

export function useQueue() {
  const [data, set] = useState<Snapshot>({
    items: [],
    settings: defaults,
    engine: '',
    versions: { current: '', bundled: '', external: false, ejs: '' },
  })
  const [error, fail] = useState('')
  const sequence = useRef(0)
  const reload = useCallback(async () => {
    if (!desktop) return
    const n = ++sequence.current
    try {
      const snapshot = await call<Snapshot>('state')
      if (sequence.current === n) {
        set(snapshot)
        fail('')
      }
    } catch (err) {
      if (sequence.current === n) fail(message(err))
    }
  }, [])
  const running = data.items.some((t) => active(t.status)) || !!data.ai?.jobs.some(pending)
  useEffect(() => {
    let alive = true
    if (desktop) {
      void call<Pick<Snapshot, 'items' | 'settings'>>('bootstrap')
        .then((initial) => {
          if (alive && initial?.settings && Array.isArray(initial.items))
            set((current) =>
              current.engine ? current : { ...current, items: initial.items, settings: initial.settings },
            )
        })
        .catch(() => {})
    }
    void reload()
    window.addEventListener('focus', reload)
    return () => {
      alive = false
      window.removeEventListener('focus', reload)
    }
  }, [reload])
  useEffect(() => {
    if (!running || error) return
    const timer = window.setTimeout(reload, 650)
    return () => window.clearTimeout(timer)
  }, [running, data, reload, error])
  return { data, error, reload }
}

type Batch = {
  token: number
  local: boolean
  urls: string[]
  entries: Clip[][]
  failures: Record<number, string>
  done: number
}
type Run = { id: number; live: Set<string> }

export function useProbe() {
  const [batch, update] = useState<Batch>()
  const [selection, select] = useState(new Set<string>())
  const current = useRef<Run>({ id: 0, live: new Set() })
  const stop = useCallback(() => {
    const { id, live } = current.current
    current.current = { id: id + 1, live: new Set() }
    live.forEach((key) => {
      void call('stop', { key }).catch(() => {})
    })
    update(undefined)
    select(new Set())
  }, [])
  const begin = useCallback(
    (urls: string[], local: boolean, playlist: boolean, cookies: string) => {
      stop()
      const run = current.current
      let next = 0
      update({ token: run.id, local, urls, entries: [], failures: {}, done: 0 })
      const probe = async () => {
        while (run === current.current && next < urls.length) {
          const i = next++
          const key = crypto.randomUUID()
          run.live.add(key)
          try {
            const spec = local ? { file: urls[i] } : { url: urls[i], playlist, cookies: cookies || undefined }
            const clips = await call<Clip[]>('inspect', { key, ...spec })
            if (run !== current.current) return
            if (!clips.length) throw Error('没有找到可用的媒体文件。')
            update((b) => {
              if (b?.token !== run.id) return b
              const entries = b.entries.slice()
              entries[i] = clips
              return { ...b, entries, done: b.done + 1 }
            })
            select((s) => {
              const copy = new Set(s)
              for (const c of clips) if (copy.size < 200) copy.add(clipKey(c))
              return copy
            })
          } catch (err) {
            if (run !== current.current) return
            update((b) =>
              b?.token === run.id
                ? { ...b, done: b.done + 1, failures: { ...b.failures, [i]: message(err) } }
                : b,
            )
          } finally {
            run.live.delete(key)
          }
        }
      }
      for (let w = 0; w < Math.min(urls.length, 3); w++) void probe()
    },
    [stop],
  )
  const clips = [...new Map((batch?.entries.flat() ?? []).map((c) => [clipKey(c), c])).values()]
  const selected = clips.filter((c) => selection.has(clipKey(c)))
  const busy = !!batch && batch.done < batch.urls.length
  return { batch, clips, selected, selection, select, stop, begin, busy }
}
export type Probe = ReturnType<typeof useProbe>
