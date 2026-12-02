import * as Menu from '@radix-ui/react-dropdown-menu'
import { useRouterState } from '@tanstack/react-router'
import { LogOut } from 'lucide-react'

import { useAuth } from '@/auth/AuthProvider'
import { Avatar, Badge } from '@/components/ui/Badge'
import { initials } from '@/lib/cn'
import { allLeaves } from './navigation'
import { NotificationBell } from './NotificationBell'

function useSectionTitle(): string {
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const leaf = allLeaves().find((l) => (l.to === '/' ? pathname === '/' : pathname.startsWith(l.to)))
  return leaf?.label ?? ''
}

export function Header() {
  const { me, logout } = useAuth()
  const section = useSectionTitle()
  if (!me) return null
  const firstName = me.displayName.split(' ')[0]

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-border bg-white px-6">
      <div className="flex items-center gap-3">
        <div className="leading-tight">
          <div className="text-sm font-semibold text-ink">{me.brandName}</div>
          {section && <div className="text-[10px] font-semibold tracking-widest text-muted uppercase">{section}</div>}
        </div>
      </div>

      <div className="flex items-center gap-4">
        <div className="hidden items-center gap-1.5 md:flex" aria-label="Your business domains">
          {me.domains.length === 0 ? (
            <Badge tone="warning">No domain access</Badge>
          ) : (
            me.domains.map((d) => (
              <Badge key={d.id} tone="brand">
                {d.code}
              </Badge>
            ))
          )}
        </div>
        <NotificationBell />
        <span className="hidden text-sm text-muted sm:inline">Welcome back, {firstName}</span>
        <Menu.Root>
          <Menu.Trigger className="rounded-full" aria-label="Account menu">
            <Avatar text={initials(me.displayName)} />
          </Menu.Trigger>
          <Menu.Portal>
            <Menu.Content align="end" sideOffset={6} className="z-50 min-w-56 rounded-md border border-border bg-white p-1 shadow-lg">
              <div className="px-3 py-2">
                <div className="text-sm font-semibold text-ink">{me.displayName}</div>
                <div className="text-xs text-muted">{me.email}</div>
                <div className="mt-1 text-xs text-muted capitalize">{me.role.replace('_', ' ')}</div>
              </div>
              <Menu.Separator className="my-1 h-px bg-border" />
              <Menu.Item
                onSelect={() => void logout()}
                className="flex cursor-pointer items-center gap-2 rounded px-3 py-2 text-sm text-ink outline-none data-[highlighted]:bg-slate-100"
              >
                <LogOut className="h-4 w-4" aria-hidden /> Sign out
              </Menu.Item>
            </Menu.Content>
          </Menu.Portal>
        </Menu.Root>
      </div>
    </header>
  )
}
