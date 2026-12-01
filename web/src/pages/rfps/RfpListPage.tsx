import { Link } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { FileText, Plus, Search } from 'lucide-react'
import { useDeferredValue, useMemo, useState } from 'react'

import type { RfpListItem } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { DueBadge, ProposalTypeBadges, RfpStatusBadge } from '@/components/rfp/RfpBadges'
import { Button } from '@/components/ui/Button'
import { Card, PageHeader } from '@/components/ui/Card'
import { DataTable } from '@/components/ui/DataTable'
import { Input, Select } from '@/components/ui/Field'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { formatDate, RFP_STATUS } from '@/lib/rfp'
import { NewRfpModal } from './NewRfpModal'
import { useProposalTypes, useRfpList } from './rfps.api'

const PAGE_SIZE = 20
const SORTS = [
  { value: '-created_at', label: 'Newest first' },
  { value: 'created_at', label: 'Oldest first' },
  { value: 'due_at', label: 'Deadline (soonest)' },
  { value: '-updated_at', label: 'Recently updated' },
  { value: 'title', label: 'Title A–Z' },
]

export function RfpListPage() {
  const { me, can } = useAuth()
  const [search, setSearch] = useState('')
  const q = useDeferredValue(search.trim())
  const [status, setStatus] = useState('')
  const [domain, setDomain] = useState('')
  const [proposalType, setProposalType] = useState('')
  const types = useProposalTypes()
  const [mine, setMine] = useState(false)
  const [archived, setArchived] = useState(false)
  const [sort, setSort] = useState('-created_at')
  const [page, setPage] = useState(1)
  const [creating, setCreating] = useState(false)

  const list = useRfpList({ q, status: status ? [status] : [], domain, proposalType, mine, archived, sort, page, pageSize: PAGE_SIZE })
  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    set(v)
    setPage(1)
  }

  const columns = useMemo<ColumnDef<RfpListItem, unknown>[]>(
    () => [
      {
        header: 'Title',
        cell: ({ row }) => (
          <Link to="/rfps/$rfpId" params={{ rfpId: row.original.id }} className="font-medium text-ink hover:text-primary hover:underline">
            {row.original.title}
            {row.original.referenceNumber && <span className="ml-2 text-xs font-normal text-muted">{row.original.referenceNumber}</span>}
          </Link>
        ),
      },
      { header: 'Customer', cell: ({ row }) => <span className="text-muted">{row.original.customer ?? '—'}</span> },
      {
        header: 'Proposal type',
        cell: ({ row }) => <ProposalTypeBadges types={row.original.proposalTypes} domainCode={row.original.domain.code} />,
      },
      { header: 'Status', cell: ({ row }) => <RfpStatusBadge status={row.original.status} outcome={row.original.outcome} /> },
      {
        header: 'Due',
        cell: ({ row }) => (
          <div className="space-y-0.5">
            <div className="text-xs">{formatDate(row.original.dueAt)}</div>
            {row.original.dueAt && row.original.status !== 'submitted' && <DueBadge dueAt={row.original.dueAt} />}
          </div>
        ),
      },
      { header: 'Owner', cell: ({ row }) => row.original.owner.displayName },
      { header: 'Files', cell: ({ row }) => <span className="text-muted">{row.original.fileCount}</span> },
      { header: 'Created', cell: ({ row }) => <span className="text-xs text-muted">{formatDate(row.original.createdAt)}</span> },
    ],
    [],
  )

  return (
    <>
      <PageHeader
        title="RFPs"
        description="Upload an RFP — requirements will be extracted, responses drafted with citations, and routed through review."
        actions={
          can('create_rfp') && (
            <Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)} disabled={!me?.domains.length}>
              New RFP
            </Button>
          )
        }
      />
      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-3">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden />
            <Input aria-label="Search RFPs" placeholder="Search title, customer, reference…" className="h-9 w-72 pl-9" value={search} onChange={(e) => reset(setSearch)(e.target.value)} />
          </div>
          <Select aria-label="Filter by status" className="h-9 w-40" value={status} onChange={(e) => reset(setStatus)(e.target.value)}>
            <option value="">All statuses</option>
            {Object.entries(RFP_STATUS).map(([k, v]) => (
              <option key={k} value={k}>
                {v.label}
              </option>
            ))}
          </Select>
          {(me?.domains.length ?? 0) > 1 && (
            <Select aria-label="Filter by domain" className="h-9 w-36" value={domain} onChange={(e) => reset(setDomain)(e.target.value)}>
              <option value="">All domains</option>
              {me?.domains.map((d) => (
                <option key={d.id} value={d.code}>
                  {d.code}
                </option>
              ))}
            </Select>
          )}
          {(types.data?.length ?? 0) > 1 && (
            <Select aria-label="Filter by proposal type" className="h-9 w-44" value={proposalType} onChange={(e) => reset(setProposalType)(e.target.value)}>
              <option value="">All proposal types</option>
              {types.data?.map((t) => (
                <option key={t.code} value={t.code}>
                  {t.name}
                </option>
              ))}
            </Select>
          )}
          <Select aria-label="Sort" className="h-9 w-44" value={sort} onChange={(e) => reset(setSort)(e.target.value)}>
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </Select>
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={mine} onChange={(e) => reset(setMine)(e.target.checked)} /> My RFPs
          </label>
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={archived} onChange={(e) => reset(setArchived)(e.target.checked)} /> Archived
          </label>
        </div>
        {list.isError ? (
          <ErrorState error={list.error} onRetry={() => void list.refetch()} />
        ) : (
          <DataTable
            caption="RFPs"
            columns={columns}
            data={list.data?.items ?? []}
            loading={list.isPending}
            page={page}
            pageSize={PAGE_SIZE}
            total={list.data?.total}
            onPageChange={setPage}
            empty={
              <EmptyState
                icon={<FileText className="h-10 w-10" aria-hidden />}
                title={q || status || domain || proposalType || mine || archived ? 'No RFPs match these filters' : 'No RFPs yet'}
                description={
                  can('create_rfp')
                    ? 'Create an RFP and upload the tender documents to get started.'
                    : 'RFPs appear here when you are added to an RFP team.'
                }
                action={
                  can('create_rfp') && !q ? (
                    <Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)} disabled={!me?.domains.length}>
                      New RFP
                    </Button>
                  ) : undefined
                }
              />
            }
          />
        )}
      </Card>
      {creating && <NewRfpModal open={creating} onOpenChange={setCreating} />}
    </>
  )
}
