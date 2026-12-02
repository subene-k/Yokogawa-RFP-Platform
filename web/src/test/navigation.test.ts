import { describe, expect, it } from 'vitest'

import { allLeaves, isGroup, NAVIGATION, visibleNavigation } from '@/layout/navigation'

const labels = (can: (p: string) => boolean) =>
  visibleNavigation(can).map((e) => (isGroup(e) ? `${e.label}[${e.children.map((c) => c.label).join(',')}]` : e.label))

describe('navigation', () => {
  it('matches the Emplay information architecture', () => {
    expect(NAVIGATION.map((e) => e.label)).toEqual([
      'Home', 'RFPs', 'Content Library', 'Assignments', 'Dashboard', 'RFP Settings',
    ])
    expect(allLeaves().map((l) => l.label)).toEqual([
      'Home', 'RFPs', 'Content Library', 'Assignments', 'Usage and Impact', 'Win-Loss Analysis',
      'Export Templates', 'RFP Eval Instructions', 'Manage Users', 'Tenant Settings', 'Tag Vocabulary', 'Audit Log',
      'AI Usage',
    ])
  })

  it('shows everything to a user with all permissions', () => {
    expect(labels(() => true)).toEqual([
      'Home', 'RFPs', 'Content Library', 'Assignments',
      'Dashboard[Usage and Impact,Win-Loss Analysis]',
      'RFP Settings[Export Templates,RFP Eval Instructions,Manage Users,Tenant Settings,Tag Vocabulary,Audit Log,AI Usage]',
    ])
  })

  it('hides Dashboard and RFP Settings from a team member', () => {
    expect(labels(() => false)).toEqual(['Home', 'RFPs', 'Content Library', 'Assignments'])
  })

  it('shows only permitted settings children', () => {
    expect(labels((p) => p === 'manage_users')).toContain('RFP Settings[Manage Users]')
  })

  it('every route is unique and absolute', () => {
    const routes = allLeaves().map((l) => l.to)
    expect(new Set(routes).size).toBe(routes.length)
    expect(routes.every((r) => r.startsWith('/'))).toBe(true)
  })
})

describe('safeRedirect', async () => {
  const { safeRedirect } = await import('@/pages/LoginPage')
  it('allows only same-app paths and never /login', () => {
    expect(safeRedirect('/rfps?x=1')).toBe('/rfps?x=1')
    expect(safeRedirect('//evil.example')).toBe('/')
    expect(safeRedirect('https://evil.example')).toBe('/')
    expect(safeRedirect('/login?redirect=/login')).toBe('/')
    expect(safeRedirect(undefined)).toBe('/')
  })
})
