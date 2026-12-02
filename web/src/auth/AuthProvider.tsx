import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from 'react'

import { ApiError, apiFetch, setUnauthorisedHandler } from '@/api/client'
import type { Me } from '@/api/types'

interface AuthState {
  me: Me | null
  loading: boolean
  can: (permission: string) => boolean
  refresh: () => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)
export const ME_KEY = ['auth', 'me'] as const

async function fetchMe(): Promise<Me | null> {
  try {
    return await apiFetch<Me>('/auth/me', { silent401: true })
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null
    throw e
  }
}

/** Applies tenant branding (accent + sidebar colours) as CSS variables. */
function applyBranding(me: Me | null): void {
  const root = document.documentElement
  if (me) {
    root.style.setProperty('--yrfp-accent', me.accentColor)
    root.style.setProperty('--yrfp-sidebar', me.sidebarColor)
    document.title = `${me.brandName} · Yokogawa`
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const query = useQuery({ queryKey: ME_KEY, queryFn: fetchMe, staleTime: 60_000, retry: false })
  const me = query.data ?? null

  useEffect(() => {
    // Any 401 from the API means the session ended: clear cached data and show the sign-in page.
    setUnauthorisedHandler(() => {
      qc.setQueryData(ME_KEY, null)
    })
    return () => setUnauthorisedHandler(null)
  }, [qc])

  useEffect(() => applyBranding(me), [me])

  const refresh = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: ME_KEY })
  }, [qc])

  const logout = useCallback(async () => {
    try {
      await apiFetch<void>('/auth/logout', { method: 'POST', silent401: true })
    } finally {
      // Set "signed out" first, then drop every other cached query. (qc.clear() removed the ME query too, which
      // detached the mounted observer, so the screen kept showing the app until the next navigation.)
      qc.setQueryData(ME_KEY, null)
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] })
    }
  }, [qc])

  const value = useMemo<AuthState>(
    () => ({
      me,
      loading: query.isPending,
      can: (p: string) => !!me?.permissions.includes(p),
      refresh,
      logout,
    }),
    [me, query.isPending, refresh, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
