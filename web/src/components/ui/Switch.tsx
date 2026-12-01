import * as RadixSwitch from '@radix-ui/react-switch'

import { cn } from '@/lib/cn'

interface SwitchProps {
  checked: boolean
  onCheckedChange: (checked: boolean) => void
  label: string
  disabled?: boolean
  showLabel?: boolean
}

export function Switch({ checked, onCheckedChange, label, disabled, showLabel = false }: SwitchProps) {
  return (
    <label className={cn('inline-flex items-center gap-2', disabled ? 'cursor-not-allowed' : 'cursor-pointer')}>
      <RadixSwitch.Root
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        aria-label={label}
        className={cn(
          'relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50',
          checked ? 'bg-primary' : 'bg-slate-300',
        )}
      >
        <RadixSwitch.Thumb
          className={cn(
            'block h-4 w-4 translate-x-0.5 rounded-full bg-white shadow transition-transform',
            checked && 'translate-x-[18px]',
          )}
        />
      </RadixSwitch.Root>
      {showLabel && <span className="text-sm text-ink">{label}</span>}
    </label>
  )
}
