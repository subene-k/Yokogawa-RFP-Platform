import { Navigate, Outlet, useRouterState } from '@tanstack/react-router'

import { useAuth } from '@/auth/AuthProvider'
import { PageLoader } from '@/components/ui/Spinner'
import { Header } from './Header'
import { Sidebar } from './Sidebar'

/** Authenticated application frame: sidebar + header + routed page. */
export function AppShell() {
  const { me, loading } = useAuth()
  const location = useRouterState({ select: (s) => s.location })

  if (loading) return <PageLoader label="Signing you in…" />
  if (!me) {
    // While the router transitions to /login this layout can render once more with the new location; never
    // redirect again from there (that produced an ever-growing ?redirect= loop).
    if (location.pathname.startsWith('/login')) return null
    const target = location.href === '/' ? undefined : location.href
    return <Navigate to="/login" search={{ redirect: target, error: undefined }} replace />
  }

  return (
    <div className="flex h-full">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Header />
        <main id="main" className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-7xl px-6 py-8">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
