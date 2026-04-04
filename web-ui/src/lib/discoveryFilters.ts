import type { DiscoveryCandidateItem, DiscoveryJob } from '@/types/discovery.d.ts'

export type DiscoveryFilterStatus = 'passed' | 'rejected' | 'unknown'

export interface DiscoveryFilterItem {
  key: string;
  label: string;
  actual: string;
  expected?: string;
  status: DiscoveryFilterStatus;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {}
}

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function formatNumber(value: number | null | undefined): string {
  if (value == null) return '-'
  return String(value)
}

function normalizeReason(reason: string | null | undefined): string {
  return String(reason || '').trim().toLowerCase()
}

function matchesReason(reason: string, aliases: string[]) {
  if (!reason) return false
  return aliases.some((alias) => reason.includes(alias))
}

function buildStage1Filters(candidate: DiscoveryCandidateItem, job: DiscoveryJob | null): DiscoveryFilterItem[] {
  const snapshot = asRecord(job?.config_snapshot)
  const thresholds = asRecord(snapshot.thresholds)
  const reasonPayload = asRecord(candidate.reason_payload)
  const stage1 = asRecord(reasonPayload.stage1)
  const rejectReason = String(stage1.reject_reason || '').trim().toLowerCase()
  const blacklistMatches = Array.isArray(stage1.blacklist_matches)
    ? stage1.blacklist_matches.map((item) => asRecord(item))
    : []

  const minPrice = asNumber(thresholds.min_price)

  const hasStage1Reject = (aliases: string[]) => matchesReason(rejectReason, aliases)
  const blacklistMatched = blacklistMatches.length > 0

  return [
    {
      key: 'price',
      label: '价格',
      actual: formatNumber(candidate.price),
      expected: minPrice != null ? `≥ ${minPrice}` : undefined,
      status: hasStage1Reject(['price']) ? 'rejected' : 'passed',
    },
    {
      key: 'blacklist',
      label: '黑名单',
      actual: blacklistMatched
        ? blacklistMatches
            .map((item) => String(item.keyword || item.matched_text || '').trim())
            .filter(Boolean)
            .join(' / ')
        : '未命中',
      expected: '不命中',
      status: blacklistMatched ? 'rejected' : 'passed',
    },
  ]
}

function buildStage2Filters(candidate: DiscoveryCandidateItem, job: DiscoveryJob | null): DiscoveryFilterItem[] {
  const snapshot = asRecord(job?.config_snapshot)
  const thresholds = asRecord(snapshot.thresholds)
  const scoreThreshold = asNumber(thresholds.candidate_item_score_min)
  const reasonPayload = asRecord(candidate.reason_payload)
  const ai = asRecord(reasonPayload.ai)
  const normalizedHardReason = normalizeReason(candidate.hard_filter_reason)

  const boolActual = (value: unknown): string => {
    if (value === true) return '是'
    if (value === false) return '否'
    return '-'
  }

  const filter = (
    key: string,
    label: string,
    actualValue: unknown,
    aliases: string[],
  ): DiscoveryFilterItem => ({
    key,
    label,
    actual: boolActual(actualValue),
    expected: '是',
    status: matchesReason(normalizedHardReason, aliases)
      ? 'rejected'
      : actualValue === true
        ? 'passed'
        : actualValue === false
          ? 'rejected'
          : 'unknown',
  })

  return [
    filter('virtual', '虚拟商品', candidate.is_virtual ?? ai.is_virtual, ['virtual']),
    filter('copyable', '可复制交付', candidate.is_copyable ?? ai.is_copyable, ['copyable', 'replicable']),
    filter('demand', '有真实需求', candidate.has_demand ?? ai.has_demand, ['demand']),
    filter(
      'specialist',
      '卖家垂直',
      candidate.seller_is_specialist ?? ai.seller_is_specialist,
      ['specialist'],
    ),
    {
      key: 'score_threshold',
      label: '评分阈值',
      actual: formatNumber(candidate.score_total),
      expected: scoreThreshold != null ? `≥ ${scoreThreshold}` : undefined,
      status: matchesReason(normalizedHardReason, ['score', 'threshold'])
        ? 'rejected'
        : candidate.score_total == null
          ? 'unknown'
          : scoreThreshold == null || candidate.score_total >= scoreThreshold
            ? 'passed'
            : 'rejected',
    },
  ]
}

export function buildCandidateDiscoveryFilters(candidate: DiscoveryCandidateItem, job: DiscoveryJob | null) {
  return {
    stage1: buildStage1Filters(candidate, job),
    stage2: buildStage2Filters(candidate, job),
  }
}
