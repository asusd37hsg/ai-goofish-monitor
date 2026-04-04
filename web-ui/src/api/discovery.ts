import { http } from '@/lib/http'
import type {
  DiscoveryBlacklistKeywordRecord,
  DiscoveryBlacklistScoreBehavior,
  DiscoveryBlacklistSearchBehavior,
  DiscoveryCandidateItem,
  DiscoveryCandidateSeller,
  DiscoveryCandidateUpdatePayload,
  DiscoveryConfig,
  DiscoveryJob,
  DiscoveryJobCreatePayload,
  DiscoveryKeywordImportResponse,
  DiscoverySellerUpdatePayload,
  DiscoverySeedKeywordRecord,
  DiscoveryPendingKeyword,
  DiscoveryPendingKeywordExtractionResponse,
  DiscoveryPendingKeywordGroupResponse,
  DiscoveryPendingKeywordImportPayload,
  DiscoveryPendingKeywordImportResponse,
  DiscoveryPendingKeywordUpdatePayload,
  DiscoveryCandidateListParams,
  DiscoverySellerListParams,
} from '@/types/discovery.d.ts'

export interface DiscoveryKeywordMutationPayload {
  keyword: string;
  group_name: string;
  enabled: boolean;
  notes?: string | null;
}

export interface DiscoveryBlacklistMutationPayload extends DiscoveryKeywordMutationPayload {
  search_behavior: DiscoveryBlacklistSearchBehavior;
  score_behavior: DiscoveryBlacklistScoreBehavior;
}

export interface DiscoveryKeywordImportPayload {
  text: string;
  group_name: string;
  enabled: boolean;
  notes?: string | null;
  source_ref?: string | null;
}

export interface DiscoveryBlacklistImportPayload extends DiscoveryKeywordImportPayload {
  search_behavior: DiscoveryBlacklistSearchBehavior;
  score_behavior: DiscoveryBlacklistScoreBehavior;
}

export async function getDiscoveryConfig(): Promise<DiscoveryConfig> {
  return await http('/api/ext/discovery/config')
}

export async function updateDiscoveryConfig(payload: DiscoveryConfig): Promise<DiscoveryConfig> {
  return await http('/api/ext/discovery/config', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function listSeedKeywords(params?: {
  group_name?: string;
  enabled?: boolean | null;
}): Promise<DiscoverySeedKeywordRecord[]> {
  return await http('/api/ext/discovery/seed-keywords', {
    params: {
      group_name: params?.group_name,
      enabled: params?.enabled == null ? undefined : String(params.enabled),
    },
  })
}

export async function listSeedKeywordGroups(): Promise<string[]> {
  const result = await http('/api/ext/discovery/seed-keywords/groups')
  return result.groups || []
}

export async function createSeedKeyword(payload: DiscoveryKeywordMutationPayload): Promise<DiscoverySeedKeywordRecord> {
  return await http('/api/ext/discovery/seed-keywords', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function updateSeedKeyword(
  id: number,
  payload: Partial<DiscoveryKeywordMutationPayload>,
): Promise<DiscoverySeedKeywordRecord> {
  return await http(`/api/ext/discovery/seed-keywords/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function deleteSeedKeyword(id: number): Promise<void> {
  await http(`/api/ext/discovery/seed-keywords/${id}`, { method: 'DELETE' })
}

export async function deleteSeedKeywordGroup(groupName: string): Promise<{ deleted_count: number }> {
  return await http(`/api/ext/discovery/seed-keywords/groups/${encodeURIComponent(groupName)}`, {
    method: 'DELETE',
  })
}

export async function importSeedKeywords(
  payload: DiscoveryKeywordImportPayload,
): Promise<DiscoveryKeywordImportResponse<DiscoverySeedKeywordRecord>> {
  return await http('/api/ext/discovery/seed-keywords/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function buildSeedKeywordExportUrl(params?: {
  group_name?: string;
  enabled?: boolean | null;
}): string {
  const searchParams = new URLSearchParams()
  if (params?.group_name) searchParams.set('group_name', params.group_name)
  if (params?.enabled != null) searchParams.set('enabled', String(params.enabled))
  const query = searchParams.toString()
  return `/api/ext/discovery/seed-keywords/export${query ? `?${query}` : ''}`
}

export function downloadSeedKeywordExport(params?: {
  group_name?: string;
  enabled?: boolean | null;
}) {
  const link = document.createElement('a')
  link.href = buildSeedKeywordExportUrl(params)
  link.download = ''
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

export async function listBlacklistKeywords(params?: {
  group_name?: string;
  enabled?: boolean | null;
}): Promise<DiscoveryBlacklistKeywordRecord[]> {
  return await http('/api/ext/discovery/blacklist-keywords', {
    params: {
      group_name: params?.group_name,
      enabled: params?.enabled == null ? undefined : String(params.enabled),
    },
  })
}

export async function listBlacklistKeywordGroups(): Promise<string[]> {
  const result = await http('/api/ext/discovery/blacklist-keywords/groups')
  return result.groups || []
}

export async function createBlacklistKeyword(
  payload: DiscoveryBlacklistMutationPayload,
): Promise<DiscoveryBlacklistKeywordRecord> {
  return await http('/api/ext/discovery/blacklist-keywords', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function updateBlacklistKeyword(
  id: number,
  payload: Partial<DiscoveryBlacklistMutationPayload>,
): Promise<DiscoveryBlacklistKeywordRecord> {
  return await http(`/api/ext/discovery/blacklist-keywords/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function deleteBlacklistKeyword(id: number): Promise<void> {
  await http(`/api/ext/discovery/blacklist-keywords/${id}`, { method: 'DELETE' })
}

export async function deleteBlacklistKeywordGroup(groupName: string): Promise<{ deleted_count: number }> {
  return await http(`/api/ext/discovery/blacklist-keywords/groups/${encodeURIComponent(groupName)}`, {
    method: 'DELETE',
  })
}

export async function importBlacklistKeywords(
  payload: DiscoveryBlacklistImportPayload,
): Promise<DiscoveryKeywordImportResponse<DiscoveryBlacklistKeywordRecord>> {
  return await http('/api/ext/discovery/blacklist-keywords/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function buildBlacklistKeywordExportUrl(params?: {
  group_name?: string;
  enabled?: boolean | null;
}): string {
  const searchParams = new URLSearchParams()
  if (params?.group_name) searchParams.set('group_name', params.group_name)
  if (params?.enabled != null) searchParams.set('enabled', String(params.enabled))
  const query = searchParams.toString()
  return `/api/ext/discovery/blacklist-keywords/export${query ? `?${query}` : ''}`
}

export function downloadBlacklistKeywordExport(params?: {
  group_name?: string;
  enabled?: boolean | null;
}) {
  const link = document.createElement('a')
  link.href = buildBlacklistKeywordExportUrl(params)
  link.download = ''
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

export async function createDiscoveryJob(payload: DiscoveryJobCreatePayload): Promise<DiscoveryJob> {
  return await http('/api/ext/discovery/jobs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function listDiscoveryJobs(): Promise<DiscoveryJob[]> {
  return await http('/api/ext/discovery/jobs')
}

export async function getDiscoveryJob(jobId: string): Promise<DiscoveryJob> {
  return await http(`/api/ext/discovery/jobs/${encodeURIComponent(jobId)}`)
}

async function postDiscoveryJobAction(jobId: string, action: 'start' | 'pause' | 'resume' | 'stop'): Promise<DiscoveryJob> {
  return await http(`/api/ext/discovery/jobs/${encodeURIComponent(jobId)}/${action}`, {
    method: 'POST',
  })
}

export async function startDiscoveryJob(jobId: string): Promise<DiscoveryJob> {
  return await postDiscoveryJobAction(jobId, 'start')
}

export async function pauseDiscoveryJob(jobId: string): Promise<DiscoveryJob> {
  return await postDiscoveryJobAction(jobId, 'pause')
}

export async function resumeDiscoveryJob(jobId: string): Promise<DiscoveryJob> {
  return await postDiscoveryJobAction(jobId, 'resume')
}

export async function stopDiscoveryJob(jobId: string): Promise<DiscoveryJob> {
  return await postDiscoveryJobAction(jobId, 'stop')
}

export async function deleteDiscoveryJob(jobId: string): Promise<void> {
  await http(`/api/ext/discovery/jobs/${encodeURIComponent(jobId)}`, {
    method: 'DELETE',
  })
}

export async function listDiscoveryJobCandidates(
  jobId: string,
  params?: DiscoveryCandidateListParams,
): Promise<DiscoveryCandidateItem[]> {
  return await http(
    `/api/ext/discovery/jobs/${encodeURIComponent(jobId)}/candidates`,
    {
      params: params as Record<string, string | number | boolean | undefined> | undefined,
    },
  )
}

export async function listDiscoveryJobSellers(
  jobId: string,
  params?: DiscoverySellerListParams,
): Promise<DiscoveryCandidateSeller[]> {
  return await http(
    `/api/ext/discovery/jobs/${encodeURIComponent(jobId)}/sellers`,
    {
      params: params as Record<string, string | number | boolean | undefined> | undefined,
    },
  )
}

export async function updateDiscoveryCandidate(
  id: number,
  payload: DiscoveryCandidateUpdatePayload,
): Promise<DiscoveryCandidateItem> {
  return await http(`/api/ext/discovery/candidates/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function deleteDiscoveryCandidate(id: number): Promise<void> {
  await http(`/api/ext/discovery/candidates/${id}`, {
    method: 'DELETE',
  })
}

export async function listDiscoveryCandidateGroups(jobId: string): Promise<string[]> {
  const result = await http(`/api/ext/discovery/jobs/${encodeURIComponent(jobId)}/candidate-groups`)
  return result.groups || []
}

export async function deleteDiscoveryCandidateGroup(jobId: string, groupName: string): Promise<{ deleted_count: number }> {
  return await http(`/api/ext/discovery/jobs/${encodeURIComponent(jobId)}/candidate-groups/${encodeURIComponent(groupName)}`, {
    method: 'DELETE',
  })
}

export async function extractDiscoveryCandidateKeywords(id: number): Promise<DiscoveryPendingKeywordExtractionResponse> {
  return await http(`/api/ext/discovery/candidates/${id}/extract-keywords`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  })
}

export async function updateDiscoverySeller(
  id: number,
  payload: DiscoverySellerUpdatePayload,
): Promise<DiscoveryCandidateSeller> {
  return await http(`/api/ext/discovery/sellers/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function deleteDiscoverySeller(id: number): Promise<void> {
  await http(`/api/ext/discovery/sellers/${id}`, {
    method: 'DELETE',
  })
}

export async function listDiscoverySellerGroups(jobId: string): Promise<string[]> {
  const result = await http(`/api/ext/discovery/jobs/${encodeURIComponent(jobId)}/seller-groups`)
  return result.groups || []
}

export async function deleteDiscoverySellerGroup(jobId: string, groupName: string): Promise<{ deleted_count: number }> {
  return await http(`/api/ext/discovery/jobs/${encodeURIComponent(jobId)}/seller-groups/${encodeURIComponent(groupName)}`, {
    method: 'DELETE',
  })
}

export async function extractDiscoverySellerKeywords(id: number): Promise<DiscoveryPendingKeywordExtractionResponse> {
  return await http(`/api/ext/discovery/sellers/${id}/extract-keywords`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  })
}

export async function listPendingKeywords(jobId: string): Promise<DiscoveryPendingKeyword[]> {
  return await http(`/api/ext/discovery/pending-keywords`, {
    params: { job_id: jobId },
  })
}

export async function listPendingKeywordGroups(jobId: string): Promise<DiscoveryPendingKeywordGroupResponse> {
  return await http(`/api/ext/discovery/pending-keywords/groups`, {
    params: { job_id: jobId },
  })
}

export async function updatePendingKeyword(id: number, payload: DiscoveryPendingKeywordUpdatePayload): Promise<DiscoveryPendingKeyword> {
  return await http(`/api/ext/discovery/pending-keywords/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function deletePendingKeyword(id: number): Promise<void> {
  await http(`/api/ext/discovery/pending-keywords/${id}`, {
    method: 'DELETE',
  })
}

export async function deletePendingKeywordGroup(jobId: string, groupName: string): Promise<{ deleted_count: number }> {
  return await http(`/api/ext/discovery/pending-keywords/groups/${encodeURIComponent(groupName)}`, {
    method: 'DELETE',
    params: {
      job_id: jobId,
    },
  })
}

export async function importPendingKeywordToSeeds(
  payload: DiscoveryPendingKeywordImportPayload,
): Promise<DiscoveryPendingKeywordImportResponse> {
  return await http('/api/ext/discovery/pending-keywords/import-to-seeds', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}
