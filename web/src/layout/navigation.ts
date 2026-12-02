import {
  BarChart3,
  BookOpen,
  ClipboardList,
  Cpu,
  FileStack,
  FileText,
  Home,
  ListChecks,
  ScrollText,
  Settings,
  SlidersHorizontal,
  Tags,
  Target,
  TrendingUp,
  Users,
  type LucideIcon,
} from 'lucide-react'

/**
 * Main navigation, mirroring Emplay's information architecture (verified live, 1 Dec 2026).
 * `permission` hides an item the user cannot use; the backend enforces the same rule independently.
 * `phase` marks modules that are delivered in a later phase of the roadmap.
 */
export interface NavLeaf {
  label: string
  to: string
  icon: LucideIcon
  permission?: string
  phase?: number
  description?: string
}

export interface NavGroup {
  label: string
  icon: LucideIcon
  permission?: string
  children: NavLeaf[]
}

export type NavEntry = NavLeaf | NavGroup

export const isGroup = (e: NavEntry): e is NavGroup => 'children' in e

export const NAVIGATION: NavEntry[] = [
  { label: 'Home', to: '/', icon: Home },
  { label: 'RFPs', to: '/rfps', icon: FileText, description: 'Create, track and manage RFPs.' },
  {
    label: 'Content Library',
    to: '/content-library',
    icon: BookOpen,
    description: 'RSBM and DES knowledge repositories used for AI-assisted responses.',
  },
  {
    label: 'Assignments',
    to: '/assignments',
    icon: ClipboardList,
    description: "Who's working on what across all active RFPs.",
  },
  {
    label: 'Dashboard',
    icon: BarChart3,
    permission: 'view_analytics',
    children: [
      { label: 'Usage and Impact', to: '/dashboard/usage', icon: TrendingUp, permission: 'view_analytics', phase: 10 },
      { label: 'Win-Loss Analysis', to: '/dashboard/win-loss', icon: Target, permission: 'view_analytics', phase: 10 },
    ],
  },
  {
    label: 'RFP Settings',
    icon: Settings,
    children: [
      { label: 'Export Templates', to: '/settings/export-templates', icon: FileStack, permission: 'manage_templates' },
      { label: 'RFP Eval Instructions', to: '/settings/eval-instructions', icon: ListChecks, permission: 'manage_settings', phase: 10 },
      { label: 'Manage Users', to: '/settings/users', icon: Users, permission: 'manage_users' },
      { label: 'Tenant Settings', to: '/settings/tenant', icon: SlidersHorizontal, permission: 'manage_settings' },
      { label: 'Tag Vocabulary', to: '/settings/tag-vocabulary', icon: Tags, permission: 'manage_settings' },
      { label: 'Audit Log', to: '/settings/audit', icon: ScrollText, permission: 'view_audit' },
      { label: 'AI Usage', to: '/settings/ai-usage', icon: Cpu, permission: 'view_analytics' },
    ],
  },
]

/** Navigation filtered to what the user may see. Groups with no visible children are dropped. */
export function visibleNavigation(can: (permission: string) => boolean, nav: NavEntry[] = NAVIGATION): NavEntry[] {
  const allowed = (p?: string) => !p || can(p)
  const out: NavEntry[] = []
  for (const entry of nav) {
    if (!allowed(entry.permission)) continue
    if (isGroup(entry)) {
      const children = entry.children.filter((c) => allowed(c.permission))
      if (children.length) out.push({ ...entry, children })
    } else {
      out.push(entry)
    }
  }
  return out
}

export function allLeaves(nav: NavEntry[] = NAVIGATION): NavLeaf[] {
  return nav.flatMap((e) => (isGroup(e) ? e.children : [e]))
}
