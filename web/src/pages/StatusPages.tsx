import { Link } from '@tanstack/react-router'
import { Construction, Lock, SearchX } from 'lucide-react'

import { Button } from '@/components/ui/Button'
import { Card, PageHeader } from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/States'
import type { NavLeaf } from '@/layout/navigation'

/** Shown for navigation entries whose module is scheduled for a later phase. No placeholder data is shown. */
export function ModulePendingPage({ item }: { item: NavLeaf }) {
  return (
    <>
      <PageHeader title={item.label} description={item.description} />
      <Card>
        <EmptyState
          icon={<Construction className="h-10 w-10" aria-hidden />}
          title={`Scheduled for Phase ${item.phase}`}
          description="This module is part of the approved delivery roadmap and is not available yet. Navigation is in place so the information architecture can be reviewed."
        />
      </Card>
    </>
  )
}

export function ForbiddenPage() {
  return (
    <Card>
      <EmptyState
        icon={<Lock className="h-10 w-10" aria-hidden />}
        title="You don't have access to this page"
        description="Ask an administrator if you need this permission."
        action={
          <Link to="/">
            <Button variant="secondary">Go to Home</Button>
          </Link>
        }
      />
    </Card>
  )
}

export function NotFoundPage() {
  return (
    <Card>
      <EmptyState
        icon={<SearchX className="h-10 w-10" aria-hidden />}
        title="Page not found"
        action={
          <Link to="/">
            <Button variant="secondary">Go to Home</Button>
          </Link>
        }
      />
    </Card>
  )
}
