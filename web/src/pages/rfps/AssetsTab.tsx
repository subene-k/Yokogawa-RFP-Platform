import { Download, FileText, Lock, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/api/client'
import type { RfpDetail, RfpFile } from '@/api/types'
import { FileDropzone } from '@/components/rfp/FileDropzone'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { EmptyState } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatBytes, formatDate, FILE_ROLE, SCAN_STATUS } from '@/lib/rfp'
import { downloadUrl, useFiles } from './rfps.api'

/** Emplay "Assets": the RFP's own tender files — the locked main document plus tender / knowledge-base /
 * reference files. (Evidence linking to requirements is added in Phase 6.) */
export function AssetsTab({ rfp }: { rfp: RfpDetail }) {
  const toast = useToast()
  const files = useFiles(rfp.id)
  const canManage = rfp.capabilities.canManageFiles
  const [pending, setPending] = useState<File[]>([])
  const [role, setRole] = useState('tender_file')
  const [include, setInclude] = useState(false)
  const [confirmRemove, setConfirmRemove] = useState<RfpFile | null>(null)

  const main = rfp.files.find((f) => f.role === 'main')
  const others = rfp.files.filter((f) => f.role !== 'main')
  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : 'The change could not be saved.')

  async function upload() {
    try {
      const res = await files.upload.mutateAsync({ files: pending, role, include })
      setPending([])
      if (res.rejectedFiles.length) toast.error(`Rejected: ${res.rejectedFiles.map((r) => `${r.filename} (${r.reason})`).join('; ')}`)
      if (res.files.length) toast.success(`${res.files.length} file(s) added.`)
    } catch (e) {
      onError(e)
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Main document" description="The requirement list is built from this file." />
        <CardBody>
          {main ? (
            <FileRow rfpId={rfp.id} file={main} locked />
          ) : (
            <EmptyState title="No main document yet" description={canManage ? 'The first file you upload becomes the main document.' : undefined} />
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Tender files" description="Amendments, appendices, clarifications and reference material. Tick a file to include it when requirements are extracted." />
        <CardBody className="space-y-3">
          {others.length === 0 && <p className="text-sm text-muted">No other files.</p>}
          {others.map((f) => (
            <FileRow
              key={f.id}
              rfpId={rfp.id}
              file={f}
              controls={
                canManage && (
                  <div className="flex flex-wrap items-center gap-3">
                    <Select
                      aria-label={`Role of ${f.filename}`}
                      className="h-8 w-40 text-xs"
                      value={f.role}
                      onChange={(e) => files.update.mutate({ fileId: f.id, patch: { role: e.target.value as 'tender_file' } }, { onError })}
                    >
                      {(['tender_file', 'knowledge_base', 'reference_only'] as const).map((r) => (
                        <option key={r} value={r}>
                          {FILE_ROLE[r]!.label}
                        </option>
                      ))}
                    </Select>
                    <label className="flex items-center gap-1 text-xs text-ink">
                      <input
                        type="checkbox"
                        checked={f.includeInExtraction}
                        onChange={(e) => files.update.mutate({ fileId: f.id, patch: { includeInExtraction: e.target.checked } }, { onError })}
                      />
                      Extract requirements
                    </label>
                    <label className="flex items-center gap-1 text-xs text-ink">
                      <input
                        type="checkbox"
                        checked={!!f.supersededAt}
                        onChange={(e) => files.update.mutate({ fileId: f.id, patch: { superseded: e.target.checked } }, { onError })}
                      />
                      Superseded
                    </label>
                    <Button variant="ghost" size="sm" aria-label={`Remove ${f.filename}`} onClick={() => setConfirmRemove(f)}>
                      <Trash2 className="h-4 w-4 text-danger" />
                    </Button>
                  </div>
                )
              }
            />
          ))}
        </CardBody>
      </Card>

      {canManage && (
        <Card>
          <CardHeader title="Add files" />
          <CardBody className="space-y-3">
            <FileDropzone files={pending} onChange={setPending} disabled={files.upload.isPending} />
            <div className="flex flex-wrap items-center gap-3">
              <Select aria-label="Role for new files" className="h-9 w-44" value={role} onChange={(e) => setRole(e.target.value)}>
                {(['tender_file', 'knowledge_base', 'reference_only'] as const).map((r) => (
                  <option key={r} value={r}>
                    {FILE_ROLE[r]!.label}
                  </option>
                ))}
              </Select>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={include} onChange={(e) => setInclude(e.target.checked)} /> Extract requirements from these files
              </label>
              <Button onClick={() => void upload()} loading={files.upload.isPending} disabled={!pending.length}>
                Upload {pending.length ? `(${pending.length})` : ''}
              </Button>
            </div>
          </CardBody>
        </Card>
      )}

      {confirmRemove && (
        <Modal
          open
          onOpenChange={(o) => !o && setConfirmRemove(null)}
          title="Remove file?"
          description={`"${confirmRemove.filename}" will be removed from this RFP. The removal is recorded in the audit log.`}
          footer={
            <>
              <Button variant="secondary" onClick={() => setConfirmRemove(null)}>
                Cancel
              </Button>
              <Button
                variant="danger"
                loading={files.remove.isPending}
                onClick={() =>
                  files.remove.mutate(confirmRemove.id, {
                    onSuccess: () => {
                      toast.success('File removed.')
                      setConfirmRemove(null)
                    },
                    onError,
                  })
                }
              >
                Remove
              </Button>
            </>
          }
        >
          <p className="text-sm text-muted">This cannot be undone from the user interface.</p>
        </Modal>
      )}
    </div>
  )
}

function FileRow({ rfpId, file, locked, controls }: { rfpId: string; file: RfpFile; locked?: boolean; controls?: React.ReactNode }) {
  const scan = SCAN_STATUS[file.scanStatus] ?? { label: file.scanStatus, tone: 'neutral' as const }
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border p-3 sm:flex-row sm:items-center">
      <div className="flex min-w-0 flex-1 items-start gap-3">
        <FileText className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate font-medium text-ink" title={file.filename}>
              {file.filename}
            </span>
            <Badge>{file.fileType.toUpperCase()}</Badge>
            <Badge tone={scan.tone}>{scan.label}</Badge>
            {locked && (
              <Badge tone="info">
                <Lock className="mr-1 h-3 w-3" aria-hidden /> Main (locked)
              </Badge>
            )}
            {file.supersededAt && <Badge tone="warning">Superseded</Badge>}
          </div>
          <div className="mt-0.5 text-xs text-muted">
            {formatBytes(file.sizeBytes)} · Added {formatDate(file.createdAt)}
            {file.uploadedByName ? ` by ${file.uploadedByName}` : ''}
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2">
        {controls}
        {file.downloadable ? (
          <a href={downloadUrl(rfpId, file.id)} className="inline-flex h-8 items-center gap-1 rounded-md px-2 text-sm text-primary hover:bg-slate-100" aria-label={`Download ${file.filename}`}>
            <Download className="h-4 w-4" /> Download
          </a>
        ) : (
          <span className="text-xs text-muted">Not downloadable</span>
        )}
      </div>
    </div>
  )
}
