import { useRef, useState } from 'react'
import type { ChangeEvent, KeyboardEvent } from 'react'
import EditIcon from './icons/EditIcon'

const inputClass =
  'w-full rounded-[10px] border border-emerald-300/30 bg-[#070b12]/80 px-2 py-1 text-[#f5f7fb] outline-none disabled:opacity-60'

type EditableTextProps = {
  value: string
  label: string
  // Shown (dimmed) instead of an empty value.
  placeholder?: string
  multiline?: boolean
  className?: string
  // Saves the new value; a rejected promise keeps the field open.
  onSave: (value: string) => Promise<void>
}

// Text with a faint pencil that turns it into a field: Enter or leaving the field saves, Escape
// cancels. Shift+Enter starts a new line in a multiline field.
export default function EditableText({
  value,
  label,
  placeholder,
  multiline = false,
  className = '',
  onSave,
}: EditableTextProps) {
  const [draft, setDraft] = useState<string | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  // Escape closes the field; a blur that may follow must not save it.
  const isCancelledRef = useRef(false)

  const save = async () => {
    if (draft === null || isSaving || isCancelledRef.current) {
      return
    }
    if (draft.trim() === value.trim()) {
      setDraft(null)
      return
    }
    setIsSaving(true)
    try {
      await onSave(draft.trim())
      setDraft(null)
    } catch {
      // The caller reports the error; the field stays open with the typed text.
    } finally {
      setIsSaving(false)
    }
  }

  const handleKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Escape') {
      isCancelledRef.current = true
      setDraft(null)
    } else if (event.key === 'Enter' && !(multiline && event.shiftKey)) {
      event.preventDefault()
      void save()
    }
  }

  if (draft !== null) {
    const fieldProps = {
      className: `${inputClass} ${className}`,
      value: draft,
      'aria-label': label,
      autoFocus: true,
      disabled: isSaving,
      onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
        setDraft(event.target.value),
      onBlur: () => void save(),
      onKeyDown: handleKeyDown,
    }
    return multiline ? <textarea rows={2} {...fieldProps} /> : <input {...fieldProps} />
  }

  return (
    <div className="group flex min-w-0 items-start gap-2">
      <span
        className={`min-w-0 [overflow-wrap:anywhere] ${className} ${value ? '' : 'text-[#738099]'}`}
      >
        {value || placeholder}
      </span>
      <button
        type="button"
        className="mt-0.5 shrink-0 cursor-pointer text-[#738099]/40 transition group-hover:text-[#738099] hover:text-[#f5f7fb] focus-visible:text-[#f5f7fb] [&_svg]:h-3.5 [&_svg]:w-3.5"
        aria-label={`Edit ${label.toLowerCase()}`}
        onClick={() => {
          isCancelledRef.current = false
          setDraft(value)
        }}
      >
        <EditIcon />
      </button>
    </div>
  )
}
