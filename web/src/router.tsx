import { createRootRoute, createRoute, createRouter, Outlet } from '@tanstack/react-router'
import type { ComponentType } from 'react'

import { useAuth } from '@/auth/AuthProvider'
import { AppShell } from '@/layout/AppShell'
import { allLeaves, type NavLeaf } from '@/layout/navigation'
import { TagVocabularyPage } from '@/pages/admin/LibrarySettingsCards'
import { ManageUsersPage } from '@/pages/admin/ManageUsersPage'
import { TenantSettingsPage } from '@/pages/admin/TenantSettingsPage'
import { AssignmentsPage } from '@/pages/collab/AssignmentsPage'
import { AuditLogPage } from '@/pages/collab/AuditLogPage'
import { AiUsagePage } from '@/pages/admin/AiUsagePage'
import { EvalInstructionsPage } from '@/pages/admin/EvalInstructionsPage'
import { UsageImpactPage } from '@/pages/dashboard/UsageImpactPage'
import { WinLossPage } from '@/pages/dashboard/WinLossPage'
import { ExportTemplatesPage } from '@/pages/export/ExportTemplatesPage'
import { HomePage } from '@/pages/HomePage'
import { ContentLibraryPage } from '@/pages/library/ContentLibraryPage'
import { LoginPage } from '@/pages/LoginPage'
import { RfpDetailPage } from '@/pages/rfps/RfpDetailPage'
import { RfpListPage } from '@/pages/rfps/RfpListPage'
import { SectionDetailPage } from '@/pages/rfps/SectionDetailPage'
import { ForbiddenPage, ModulePendingPage, NotFoundPage } from '@/pages/StatusPages'

/** Pages implemented so far, keyed by route. Every other nav entry renders its "scheduled for phase N" page. */
const IMPLEMENTED: Record<string, ComponentType> = {
  '/': HomePage,
  '/rfps': RfpListPage,
  '/content-library': ContentLibraryPage,
  '/settings/users': ManageUsersPage,
  '/settings/tenant': TenantSettingsPage,
  '/settings/tag-vocabulary': TagVocabularyPage,
  '/assignments': AssignmentsPage,
  '/settings/audit': AuditLogPage,
  '/settings/export-templates': ExportTemplatesPage,
  '/settings/ai-usage': AiUsagePage,
  '/settings/eval-instructions': EvalInstructionsPage,
  '/dashboard/usage': UsageImpactPage,
  '/dashboard/win-loss': WinLossPage,
}

/** Client-side guard for UX only; the API enforces the same permission on every request. */
function Guarded({ item }: { item: NavLeaf }) {
  const { can } = useAuth()
  if (item.permission && !can(item.permission)) return <ForbiddenPage />
  const Page = IMPLEMENTED[item.to]
  return Page ? <Page /> : <ModulePendingPage item={item} />
}

const rootRoute = createRootRoute({ component: Outlet, notFoundComponent: NotFoundPage })

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/login',
  component: LoginPage,
  validateSearch: (s: Record<string, unknown>) => ({
    redirect: typeof s.redirect === 'string' ? s.redirect : undefined,
    error: typeof s.error === 'string' ? s.error : undefined,
  }),
})

const appRoute = createRoute({ getParentRoute: () => rootRoute, id: 'app', component: AppShell, notFoundComponent: NotFoundPage })

const pageRoutes = allLeaves().map((item) =>
  createRoute({ getParentRoute: () => appRoute, path: item.to, component: () => <Guarded item={item} /> }),
)

const rfpDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/rfps/$rfpId',
  component: RfpDetailPage,
  validateSearch: (s: Record<string, unknown>): { tab?: string } => (typeof s.tab === 'string' ? { tab: s.tab } : {}),
})

const sectionRoute = createRoute({ getParentRoute: () => appRoute, path: '/rfps/$rfpId/sections/$sectionId', component: SectionDetailPage })

const routeTree = rootRoute.addChildren([loginRoute, appRoute.addChildren([...pageRoutes, rfpDetailRoute, sectionRoute])])

export const router = createRouter({ routeTree, defaultPreload: 'intent' })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
