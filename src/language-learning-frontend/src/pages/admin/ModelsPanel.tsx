import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { factoryResetModels, fetchModels, replaceModel } from '../../api/models'
import { panelClass, primaryButtonClass } from '../../components/ui/classes'
import { signLanguageLabel } from '../../data/languages'
import type { LanguageModel, SignLanguage } from '../../types/learning'

// Modele rozpoznawania w model-service: jeden na język. Podmiana i ustawienia fabryczne idą przez backend LL.
export default function ModelsPanel() {
  const [models, setModels] = useState<LanguageModel[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [busy, setBusy] = useState<SignLanguage | 'reset' | null>(null)
  const fileInputs = useRef<Partial<Record<SignLanguage, HTMLInputElement | null>>>({})

  useEffect(() => {
    let isMounted = true
    void fetchModels()
      .then((data) => {
        if (isMounted) setModels(data)
      })
      .catch((err: unknown) => {
        if (isMounted) toast.error(err instanceof Error ? err.message : 'Failed to fetch recognition models.')
      })
      .finally(() => {
        if (isMounted) setIsLoading(false)
      })
    return () => {
      isMounted = false
    }
  }, [])

  const handleReplace = async (language: SignLanguage, file: File | undefined) => {
    if (!file) return
    if (!confirm(`Replace the ${signLanguageLabel(language)} model with ${file.name}? Lessons in this language will use it at once.`)) return
    setBusy(language)
    try {
      const updated = await replaceModel(language, file)
      setModels((rows) => rows.map((row) => (row.language === language ? updated : row)))
      toast.success(`${language.toUpperCase()} model replaced: ${updated.num_classes} signs.`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to replace the model.')
    } finally {
      setBusy(null)
    }
  }

  const handleFactoryReset = async () => {
    if (!confirm('Restore the default models of all languages from the project release? Uploaded models will be replaced.')) return
    setBusy('reset')
    try {
      setModels(await factoryResetModels())
      toast.success('Default models restored.')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to restore the default models.')
    } finally {
      setBusy(null)
    }
  }

  if (isLoading) {
    return <div className="mt-12 flex justify-center text-subtle">Loading recognition models...</div>
  }

  return (
    <div className="mt-6 flex flex-col gap-4">
      <p className="m-0 max-w-3xl text-sm text-muted">
        Each sign language has one recognition model. Units choose a language, and all their lessons use its model.
        A new model is a <code>&lt;language&gt;.zip</code> package from <code>isolated-sign-trainer publish</code>; the
        current model keeps working until the new one is loaded.
      </p>

      <div className="grid gap-4 md:grid-cols-2">
        {models.map((model) => (
          <div key={model.language} className={`${panelClass} flex flex-col gap-3 p-5`}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <span className="text-[0.7rem] font-bold tracking-wider text-positive uppercase">{model.language}</span>
                <h3 className="m-0 text-lg font-semibold text-foreground">{signLanguageLabel(model.language)}</h3>
              </div>
              <span
                className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${
                  model.loaded
                    ? 'border-emerald-400/30 bg-emerald-500/10 text-positive'
                    : 'border-red-400/30 bg-red-500/10 text-red-300'
                }`}
              >
                {model.loaded ? 'Loaded' : 'No model'}
              </span>
            </div>

            {model.loaded && model.manifest ? (
              <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                <dt className="text-muted">Signs</dt>
                <dd className="m-0 text-foreground">{model.num_classes} ({model.faiss_size} reference recordings)</dd>
                <dt className="text-muted">Published</dt>
                <dd className="m-0 text-foreground">{model.manifest.published_at ?? '—'}</dd>
                <dt className="text-muted">Encoder</dt>
                <dd className="m-0 break-all text-foreground">{model.manifest.encoder ?? '—'}</dd>
                <dt className="text-muted">Dictionary</dt>
                <dd className="m-0 break-all text-foreground">{model.manifest.index?.source ?? '—'}</dd>
              </dl>
            ) : (
              <p className="m-0 text-sm text-muted">
                Lessons in this language cannot recognize signs. Upload a model or restore the defaults.
              </p>
            )}

            {model.manifest?.classes && (
              <details className="text-sm">
                <summary className="cursor-pointer text-muted">Recognized signs</summary>
                <p className="m-0 mt-2 text-foreground">{model.manifest.classes.join(', ')}</p>
              </details>
            )}

            <div className="mt-auto pt-1">
              <input
                ref={(element) => {
                  fileInputs.current[model.language] = element
                }}
                type="file"
                accept=".zip,application/zip"
                className="hidden"
                onChange={(e) => {
                  void handleReplace(model.language, e.target.files?.[0])
                  e.target.value = ''
                }}
              />
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => fileInputs.current[model.language]?.click()}
                className={`${primaryButtonClass} !min-h-10 text-sm`}
              >
                {busy === model.language ? 'Loading model…' : 'Replace model'}
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => void handleFactoryReset()}
          className="cursor-pointer rounded-xl border border-red-400/25 px-4 py-2.5 text-sm font-medium text-red-300 enabled:hover:bg-red-400/10 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {busy === 'reset' ? 'Restoring default models…' : 'Restore default models'}
        </button>
        <span className="text-xs text-subtle">Downloads the models of all languages from the project release on GitHub.</span>
      </div>
    </div>
  )
}
