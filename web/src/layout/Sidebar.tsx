import { Link, useRouterState } from '@tanstack/react-router'
import { ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'

import { useAuth } from '@/auth/AuthProvider'
import { cn } from '@/lib/cn'
import { isGroup, visibleNavigation, type NavLeaf } from './navigation'

function LeafLink({ item, collapsed, nested }: { item: NavLeaf; collapsed: boolean; nested?: boolean }) {
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const active = item.to === '/' ? pathname === '/' : pathname === item.to || pathname.startsWith(`${item.to}/`)
  const Icon = item.icon
  return (
    <Link
      to={item.to}
      title={collapsed ? item.label : undefined}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'flex items-center gap-3 rounded-md py-2 text-sm transition-colors',
        nested && !collapsed ? 'pr-3 pl-9 text-[13px]' : 'px-3',
        active
          ? 'relative bg-white/12 font-semibold text-white before:absolute before:top-1 before:bottom-1 before:left-0 before:w-1 before:rounded-r before:bg-brand'
          : 'text-white/80 hover:bg-white/8 hover:text-white',
      )}
    >
      <Icon className="h-4 w-4 shrink-0" aria-hidden />
      {!collapsed && <span className="truncate">{item.label}</span>}
    </Link>
  )
}

export function Sidebar() {
  const { can, me } = useAuth()
  const [collapsed, setCollapsed] = useState(false)
  const [open, setOpen] = useState<Record<string, boolean>>({ Dashboard: true, 'RFP Settings': true })
  const nav = visibleNavigation(can)

  return (
    <aside
      className={cn(
        'flex h-full shrink-0 flex-col bg-sidebar text-white transition-[width] duration-200',
        collapsed ? 'w-16' : 'w-60',
      )}
      aria-label="Main navigation"
    >
      <div className="flex h-14 items-center gap-2 border-b border-white/10 px-4">
        <span className="text-lg font-extrabold tracking-wider">{collapsed ? 'Y' : 'YOKOGAWA'}</span>
        {!collapsed && (
          <span className="border-l border-white/30 pl-2 text-[10px] leading-tight font-semibold text-white/80">
            {me?.brandName ?? 'RFP Platform'}
          </span>
        )}
      </div>

      <nav className="flex-1 space-y-0.5 overflow-y-auto px-2 py-3">
        {nav.map((entry) =>
          isGroup(entry) ? (
            <div key={entry.label} className="pt-1">
              <button
                type="button"
                onClick={() => setOpen((o) => ({ ...o, [entry.label]: !o[entry.label] }))}
                aria-expanded={!!open[entry.label]}
                title={collapsed ? entry.label : undefined}
                className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm text-white/80 hover:bg-white/8 hover:text-white"
              >
                <entry.icon className="h-4 w-4 shrink-0" aria-hidden />
                {!collapsed && (
                  <>
                    <span className="flex-1 text-left">{entry.label}</span>
                    <ChevronDown className={cn('h-4 w-4 transition-transform', !open[entry.label] && '-rotate-90')} aria-hidden />
                  </>
                )}
              </button>
              {(open[entry.label] || collapsed) && (
                <div className="space-y-0.5">
                  {entry.children.map((c) => (
                    <LeafLink key={c.to} item={c} collapsed={collapsed} nested />
                  ))}
                </div>
              )}
            </div>
          ) : (
            <LeafLink key={entry.to} item={entry} collapsed={collapsed} />
          ),
        )}
      </nav>

      <div className="border-t border-white/10 p-2">
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm text-white/70 hover:bg-white/8 hover:text-white"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          {!collapsed && <span>Collapse</span>}
        </button>
      </div>
    </aside>
  )
}
