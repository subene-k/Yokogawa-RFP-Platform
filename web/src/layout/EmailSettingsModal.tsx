import { useEffect, useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { InlineError } from '@/components/ui/States'
import { Switch } from '@/components/ui/Switch'
import { useToast } from '@/components/ui/Toast'
import { useNotificationPreferences, useSaveNotificationPreferences } from '@/pages/collab/collab.api'

const KIND_LABELS: Record<string, string> = {
  section_assigned: 'A section is assigned to me',
  section_reassigned: 'My sections are reassigned',
  review_requested: 'An answer needs my review',
  changes_requested: 'Changes are requested on my answer',
  section_approved: 'My answer is approved',
  comment_added: 'Someone comments on my section',
  due_soon: 'Reminder: my sections are due soon',
  overdue: 'Reminder: my sections are overdue',
}

/** Per-user e-mail choices (D-071). In-app notifications always stay on. */
export function EmailSettingsModal({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const prefs = useNotificationPreferences(open)
  const save = useSaveNotificationPreferences()
  const toast = useToast()
  const [emailEnabled, setEmailEnabled] = useState(true)
  const [reminders, setReminders] = useState(true)
  const [off, setOff] = useState<string[]>([])

  useEffect(() => {
    if (open && prefs.data) {
      setEmailEnabled(prefs.data.emailEnabled ?? true)
      setReminders(prefs.data.remindersEnabled ?? true)
      setOff(prefs.data.emailKindsOff ?? [])
    }
  }, [open, prefs.data])

  const kinds = prefs.data?.kinds ?? []
  const toggle = (k: string, on: boolean) => setOff((xs) => (on ? xs.filter((x) => x !== k) : [...xs, k]))
  const submit = () =>
    save.mutate(
      { emailEnabled, emailKindsOff: off, remindersEnabled: reminders },
      {
        onSuccess: () => {
          toast.success('E-mail settings saved.')
          onOpenChange(false)
        },
      },
    )

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title="E-mail settings"
      description="Choose which notifications are also sent to you by e-mail. You always see them under the bell."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={submit} loading={save.isPending} disabled={!prefs.data}>Save</Button>
        </>
      }
    >
      {prefs.isError && <InlineError message="Could not load your settings." />}
      {save.isError && <InlineError message={save.error.message} />}
      {prefs.data && !prefs.data.emailConfigured && (
        <p className="mb-3 rounded bg-amber-50 px-3 py-2 text-sm text-amber-900">E-mail delivery is not set up on this server yet; your choices are kept for when it is.</p>
      )}
      <div className="space-y-4">
        <Switch checked={emailEnabled} onCheckedChange={setEmailEnabled} label="Send me notification e-mails" showLabel />
        <fieldset disabled={!emailEnabled} className={emailEnabled ? '' : 'opacity-50'}>
          <legend className="mb-2 text-sm font-medium text-ink">E-mail me when</legend>
          <ul className="space-y-2" role="list">
            {kinds.map((k) => (
              <li key={k}>
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" className="h-4 w-4" checked={!off.includes(k)} onChange={(e) => toggle(k, e.target.checked)} />
                  {KIND_LABELS[k] ?? k}
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
        <div className="border-t border-border pt-3">
          <Switch checked={reminders} onCheckedChange={setReminders} label="Due-date reminders (in-app and e-mail)" showLabel />
          <p className="mt-1 text-xs text-muted">A daily reminder when sections you own or contribute to are due soon or overdue.</p>
        </div>
      </div>
    </Modal>
  )
}
