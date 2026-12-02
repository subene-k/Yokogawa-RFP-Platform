import * as Menu from '@radix-ui/react-dropdown-menu'
import { useNavigate } from '@tanstack/react-router'
import { Bell, Settings } from 'lucide-react'
import { useState } from 'react'

import type { NotificationItem } from '@/api/types'
import { formatDateTime } from '@/lib/cn'
import { useMarkRead, useNotifications } from '@/pages/collab/collab.api'
import { EmailSettingsModal } from './EmailSettingsModal'

/** In-app notifications (Phase 7): unread count, latest 30, click to open, mark all read. */
export function NotificationBell() {
  const data = useNotifications()
  const mark = useMarkRead()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const unread = data.data?.unread ?? 0
  const openItem = (n: NotificationItem) => {
    if (!n.read) mark.mutate({ ids: [n.id] })
    setOpen(false)
    if (n.link) void navigate({ to: n.link })
  }
  return (
    <>
    <Menu.Root open={open} onOpenChange={setOpen} modal={false}>
      <Menu.Trigger className="relative rounded-full p-1.5 text-slate-600 hover:bg-slate-100" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}>
        <Bell className="h-5 w-5" aria-hidden />
        {unread > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-4 rounded-full bg-danger px-1 text-center text-[10px] leading-4 font-semibold text-white" data-testid="unread-count">
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={6} className="z-50 w-96 rounded-md border border-border bg-white shadow-lg" aria-label="Notifications panel">
          <div className="flex items-center justify-between border-b border-border px-3 py-2">
            <span className="text-sm font-semibold">Notifications</span>
            {unread > 0 && (
              <Menu.Item onSelect={(e) => { e.preventDefault(); mark.mutate({ all: true }) }} className="cursor-pointer rounded px-1 text-xs text-primary outline-none hover:underline data-[highlighted]:underline">Mark all read</Menu.Item>
            )}
          </div>
          <ul className="max-h-96 overflow-auto" aria-label="Notification list" role="list">
            {(data.data?.items ?? []).map((n) => (
              <li key={n.id}>
                <Menu.Item onSelect={() => openItem(n)} className={`block w-full cursor-pointer px-3 py-2 text-left outline-none data-[highlighted]:bg-slate-50 ${n.read ? '' : 'bg-sky-50'}`}>
                  <div className="text-sm font-medium text-ink">{n.title}</div>
                  {n.body && <div className="line-clamp-2 text-xs text-muted">{n.body}</div>}
                  <div className="mt-0.5 text-[11px] text-slate-500">{n.actor ? `${n.actor.displayName} · ` : ''}{formatDateTime(n.createdAt)}</div>
                </Menu.Item>
              </li>
            ))}
            {!data.data?.items.length && <li className="px-3 py-6 text-center text-sm text-muted">No notifications yet.</li>}
          </ul>
          <div className="border-t border-border px-3 py-2">
            <Menu.Item onSelect={() => { setOpen(false); setSettingsOpen(true) }} className="flex cursor-pointer items-center gap-1.5 rounded text-xs text-primary outline-none hover:underline data-[highlighted]:underline">
              <Settings className="h-3.5 w-3.5" aria-hidden /> E-mail settings
            </Menu.Item>
          </div>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
    <EmailSettingsModal open={settingsOpen} onOpenChange={setSettingsOpen} />
    </>
  )
}
