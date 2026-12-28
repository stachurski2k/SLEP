import type { LanguageModel, SignLanguage } from '../types/learning'
import { authenticatedFetch, parseApiError } from './client'

// Modele języków w model-service, przez backend LL (zapis wymaga roli administratora).
export async function fetchModels(): Promise<LanguageModel[]> {
  const response = await authenticatedFetch('/api/v1/models')
  if (!response.ok) {
    throw new Error(await parseApiError(response, 'Failed to fetch recognition models.'))
  }
  return response.json() as Promise<LanguageModel[]>
}

export async function replaceModel(language: SignLanguage, file: File): Promise<LanguageModel> {
  const formData = new FormData()
  formData.append('package', file, file.name)
  const response = await authenticatedFetch(`/api/v1/models/${language}`, { method: 'PUT', body: formData })
  if (!response.ok) {
    throw new Error(await parseApiError(response, 'Failed to replace the model.'))
  }
  return response.json() as Promise<LanguageModel>
}

export async function factoryResetModels(): Promise<LanguageModel[]> {
  const response = await authenticatedFetch('/api/v1/models/factory-reset', { method: 'POST' })
  if (!response.ok) {
    throw new Error(await parseApiError(response, 'Failed to restore the default models.'))
  }
  return response.json() as Promise<LanguageModel[]>
}
