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

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item)).filter(Boolean) : []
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
  const penalties = asStringArray(stage1.penalties)
  const rejectReason = String(stage1.reject_reason || '').trim().toLowerCase()

  const minPrice = asNumber(thresholds.min_price)
  const minWants = asNumber(thresholds.min_wants)
  const minViews = asNumber(thresholds.min_views)
  const minFeedback = asNumber(thresholds.min_seller_feedback_count)

  const hasPenalty = (aliases: string[]) => penalties.some((entry) => matchesReason(entry.toLowerCase(), aliases))
    || matchesReason(rejectReason, aliases)

  return [
    {
      key: 'price',
      label: '价格',
      actual: formatNumber(candidate.price),
      expected: minPrice != null ? `≥ ${minPrice}` : undefined,
      status: hasPenalty(['price']) ? 'rejected' : 'passed',
    },
    {
      key: 'wants',
      label: '想要数',
      actual: formatNumber(candidate.wants_count),
      expected: minWants != null ? `≥ ${minWants}` : undefined,
      status: hasPenalty(['want']) ? 'rejected' : 'passed',
    },
    {
      key: 'views',
      label: '浏览数',
      actual: formatNumber(candidate.view_count),
      expected: minViews != null ? `≥ ${minViews}` : undefined,
      status: hasPenalty(['view', 'browse']) ? 'rejected' : 'passed',
    },
    {
      key: 'feedback',
      label: '卖家评价数',
      actual: formatNumber(candidate.seller_feedback_count),
      expected: minFeedback != null ? `≥ ${minFeedback}` : undefined,
      status: hasPenalty(['feedback', 'rating']) ? 'rejected' : 'passed',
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
