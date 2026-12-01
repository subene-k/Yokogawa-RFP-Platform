import { Link } from '@tanstack/react-router'
import { FileText } from 'lucide-react'

import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Card, CardBody, CardHeader, PageHeader } from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/States'
import { allLeaves } from '@/layout/navigation'

/**
 * Phase 1 home: shows the signed-in user's real access (role, domains, permitted modules).
 * RFP tiles and recent activity (Emplay Home) are delivered in Phase 2 with RFP management.
 */
export function HomePage() {
  const { me, can } = useAuth()
  if (!me) return null
  const modules = allLeaves().filter((l) => l.to !== '/' && (!l.permission || can(l.permission)))

  return (
    <>
      <PageHeader title={`Welcome back, ${me.displayName.split(' ')[0]}`} description={`Signed in as ${me.email}`} />

      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader title="Your access" />
          <CardBody className="space-y-3 text-sm">
            <div className="flex justify-between">
              <span className="text-muted">Role</span>
              <span className="font-medium capitalize">{me.role.replace('_', ' ')}</span>
            </div>
            <div className="flex items-start justify-between gap-4">
              <span className="text-muted">Business domains</span>
              <span className="flex flex-wrap justify-end gap-1">
                {me.domains.length ? me.domains.map((d) => <Badge key={d.id} tone="brand">{d.code}</Badge>) : <Badge tone="warning">None assigned</Badge>}
              </span>
            </div>
            {me.domains.length === 0 && (
              <p className="text-xs text-muted">You will not see any RFPs or library content until an administrator assigns you to RSBM or DES.</p>
            )}
          </CardBody>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="Modules" description="Modules are released phase by phase. Unavailable modules show their planned phase." />
          <CardBody>
            <ul className="grid gap-2 sm:grid-cols-2">
              {modules.map((m) => (
                <li key={m.to}>
                  <Link to={m.to} className="flex items-center justify-between rounded-md border border-border px-3 py-2 text-sm hover:border-brand hover:bg-cyan-50/40">
                    <span className="flex items-center gap-2">
                      <m.icon className="h-4 w-4 text-primary" aria-hidden />
                      {m.label}
                    </span>
                    {m.phase ? <Badge>Phase {m.phase}</Badge> : <Badge tone="success">Available</Badge>}
                  </Link>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      </div>

      <Card className="mt-6">
        <EmptyState
          icon={<FileText className="h-10 w-10" aria-hidden />}
          title="RFP dashboard arrives in Phase 2"
          description="The New / In Progress / Ready to Export / Due this week tiles and recent activity will be calculated from real RFP data once RFP management is delivered."
        />
      </Card>
    </>
  )
}
