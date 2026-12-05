import type { RouteLocationRaw } from 'vue-router'

import type { AssistantEvidence, ResourceLink } from '@/types/api'

/** Resolve a supported resource to an internal route, or return undefined for an invalid destination. */
export function resourceRoute(resource?: AssistantEvidence['resource'] | Pick<ResourceLink, 'type' | 'id'>): RouteLocationRaw | undefined {
  if (!resource) return undefined
  const id = String(resource.id ?? '')
  if (resource.type === 'stats') return '/stat'
  if (resource.type === 'document' && /^\d+$/.test(id)) return { path: '/documents', query: { documentId: id } }
  if (resource.type === 'question' && /^\d+$/.test(id)) return { path: '/practice', query: { questionId: id } }
  if (resource.type === 'school' && /^[1-9]\d*$/.test(id)) return `/schools/${id}`
  if (resource.type === 'practice' && /^[a-zA-Z0-9-]{1,64}$/.test(id)) return `/practice/session/${encodeURIComponent(id)}`
  return undefined
}
export function safeSourceUrl(value?: string) {
  if (!value) return undefined
  try { const url = new URL(value); return url.protocol === 'https:' && !url.username && !url.password ? value : undefined } catch { return undefined }
}
