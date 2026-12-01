import type { SectionItem } from '@/api/types'

/**
 * Rows to show for a flat, document-ordered section list given the collapsed group ids.
 * A collapsed group hides all its descendants; the list itself is already ordered parents-first by the API.
 */
export function visibleRows(items: SectionItem[], collapsed: ReadonlySet<string>): SectionItem[] {
  const hidden = new Set<string>()
  const out: SectionItem[] = []
  for (const item of items) {
    if (item.parentId && (hidden.has(item.parentId) || collapsed.has(item.parentId))) {
      hidden.add(item.id)
      continue
    }
    out.push(item)
  }
  return out
}

/** Ids of every group (used by "Collapse all"). */
export const groupIds = (items: SectionItem[]) => items.filter((i) => i.nodeKind === 'group').map((i) => i.id)

/** Leaves (sections that can be assigned and answered) among the selected ids. */
export function selectableLeaves(items: SectionItem[], selected: ReadonlySet<string>): string[] {
  return items.filter((i) => selected.has(i.id) && i.nodeKind === 'leaf').map((i) => i.id)
}

/** Owner first, then contributors, then reviewers. */
export function sortedAssignees(item: SectionItem) {
  const order: Record<string, number> = { owner: 0, contributor: 1, reviewer: 2 }
  return [...item.assignees].sort((a, b) => (order[a.role] ?? 9) - (order[b.role] ?? 9))
}
