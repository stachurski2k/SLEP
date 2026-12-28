import { useCallback, useEffect, useRef } from 'react'
import { toast } from 'sonner'
import type { SignLanguage } from '../../types/learning'

// Glosy PJM mają polskie etykiety, a glosy ASL angielskie, więc czyta je głos tego języka.
const speechLanguage: Record<SignLanguage, string> = { pjm: 'pl-PL', asl: 'en-US' }

// Synteza mowy przeglądarki (Web Speech API); głosy zależą od przeglądarki i systemu.
export function useSpeech(language: SignLanguage) {
  const voicesRef = useRef<SpeechSynthesisVoice[]>([])
  const warnedRef = useRef<string | null>(null)
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window

  useEffect(() => {
    if (!supported) return
    // Lista głosów doczytuje się asynchronicznie (zdarzenie voiceschanged).
    const load = () => {
      voicesRef.current = window.speechSynthesis.getVoices()
    }
    load()
    window.speechSynthesis.addEventListener('voiceschanged', load)
    return () => {
      window.speechSynthesis.removeEventListener('voiceschanged', load)
      window.speechSynthesis.cancel()
    }
  }, [supported])

  // Zmiana języka przerywa to, co jest jeszcze czytane.
  useEffect(() => {
    if (supported) window.speechSynthesis.cancel()
  }, [language, supported])

  const speak = useCallback((text: string, interrupt = false) => {
    if (!supported) {
      toast.error('This browser does not support speech synthesis.')
      return
    }
    const lang = speechLanguage[language]
    const prefix = lang.split('-')[0]
    const voice = voicesRef.current.find((v) => v.lang === lang)
      ?? voicesRef.current.find((v) => v.lang.toLowerCase().startsWith(prefix))
    if (!voice && voicesRef.current.length > 0) {
      if (warnedRef.current !== lang) toast.error(`No ${lang} voice is installed in this browser.`)
      warnedRef.current = lang
      return
    }
    if (interrupt) window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = lang
    if (voice) utterance.voice = voice
    window.speechSynthesis.speak(utterance)
  }, [language, supported])

  const cancel = useCallback(() => {
    if (supported) window.speechSynthesis.cancel()
  }, [supported])

  return { speak, cancel, supported }
}
