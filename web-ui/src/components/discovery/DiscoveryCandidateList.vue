<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { buildCandidateDiscoveryFilters } from '@/lib/discoveryFilters'
import type {
  DiscoveryCandidateItem,
  DiscoveryCandidateSortBy,
  DiscoveryJob,
  DiscoverySortOption,
  DiscoverySortOrder,
} from '@/types/discovery.d.ts'

const props = defineProps<{
  selected_job: DiscoveryJob | null;
  candidates: DiscoveryCandidateItem[];
  candidate_groups: string[];
  sort_by: DiscoveryCandidateSortBy;
  sort_order: DiscoverySortOrder;
  sort_options: DiscoverySortOption<DiscoveryCandidateSortBy>[];
  sort_order_options: DiscoverySortOption<DiscoverySortOrder>[];
  loading?: boolean;
}>()

const emit = defineEmits<{
  (e: 'update-candidate', payload: { id: number; data: { group_name?: string; summary?: string | null } }): void
  (e: 'delete-candidate', id: number): void
  (e: 'extract-candidate-keywords', id: number): void
  (e: 'clear-candidate-group', group_name: string): void
  (e: 'update:sortBy', value: DiscoveryCandidateSortBy): void
  (e: 'update:sortOrder', value: DiscoverySortOrder): void
}>()

const { t } = useI18n()
const expandedId = ref<number | null>(null)
const editCache = reactive<Record<number, { group_name: string; summary: string }>>({})

function formatNumber(value: number | null | undefined): string {
  if (value == null) return '-'
  return String(value)
}

function formatPrice(candidate: DiscoveryCandidateItem): string {
  if (candidate.price != null) return `¥${candidate.price}`
  if (candidate.price_text) return candidate.price_text
  return '-'
}

function scoreBreakdownEntries(candidate: DiscoveryCandidateItem) {
  return Object.entries(candidate.score_breakdown || {})
}

function candidateFilters(candidate: DiscoveryCandidateItem) {
  return buildCandidateDiscoveryFilters(candidate, props.selected_job)
}

function filterStatusClass(status: 'passed' | 'rejected' | 'unknown') {
  if (status === 'passed') return 'border-emerald-200 bg-emerald-50 text-emerald-700'
  if (status === 'rejected') return 'border-rose-200 bg-rose-50 text-rose-700'
  return 'border-slate-200 bg-slate-50 text-slate-500'
}

function ensureCache(candidate: DiscoveryCandidateItem) {
  if (!editCache[candidate.id]) {
    editCache[candidate.id] = {
      group_name: candidate.group_name,
      summary: candidate.summary || '',
    }
  }
}

function toggleExpand(candidate: DiscoveryCandidateItem) {
  if (expandedId.value === candidate.id) {
    expandedId.value = null
    return
  }
  ensureCache(candidate)
  expandedId.value = candidate.id
}

function saveCandidate(candidate: DiscoveryCandidateItem) {
  ensureCache(candidate)
  const cache = editCache[candidate.id]
  if (!cache) return
  emit('update-candidate', {
    id: candidate.id,
    data: {
      group_name: cache.group_name,
      summary: cache.summary,
    },
  })
}

function getCandidateEditCache(candidate: DiscoveryCandidateItem) {
  ensureCache(candidate)
  return editCache[candidate.id]
}

function getCandidateGroupName(candidate: DiscoveryCandidateItem): string {
  return getCandidateEditCache(candidate)?.group_name || ''
}

function setCandidateGroupName(candidate: DiscoveryCandidateItem, value: string | number) {
  const cache = getCandidateEditCache(candidate)
  if (!cache) return
  cache.group_name = String(value)
}

function getCandidateSummary(candidate: DiscoveryCandidateItem): string {
  return getCandidateEditCache(candidate)?.summary || ''
}

function setCandidateSummary(candidate: DiscoveryCandidateItem, value: string | number) {
  const cache = getCandidateEditCache(candidate)
  if (!cache) return
  cache.summary = String(value)
}

function sellerHistorySummary(candidate: DiscoveryCandidateItem): string {
  const sellerProfile = candidate.raw_payload?.seller_profile as Record<string, unknown> | undefined
  const sourceCandidateIds = candidate.raw_payload?.source_candidate_ids as unknown[] | undefined
  const parts: string[] = []
  if (sellerProfile?.seller_nickname) {
    parts.push(String(sellerProfile.seller_nickname))
  }
  if (sellerProfile?.introduction) {
    parts.push(String(sellerProfile.introduction))
  }
  if (Array.isArray(sourceCandidateIds) && sourceCandidateIds.length > 0) {
    parts.push(`${t('discovery.candidates.sourceCandidateCount')}: ${sourceCandidateIds.length}`)
  }
  return parts.join(' / ') || '-'
}
</script>

<template>
  <Card>
    <CardHeader>
      <div class="flex items-start justify-between gap-4">
        <div>
          <CardTitle>{{ t('discovery.candidates.title') }}</CardTitle>
          <CardDescription>
            <template v-if="selected_job">
              {{ t('discovery.candidates.descriptionWithJob', { job: selected_job.job_name }) }}
            </template>
            <template v-else>
              {{ t('discovery.candidates.descriptionNoJob') }}
            </template>
          </CardDescription>
        </div>
        <div v-if="selected_job" class="flex flex-wrap items-center gap-2">
          <span class="text-sm text-slate-500">{{ t('discovery.sort.label') }}</span>
          <Select
            :model-value="props.sort_by"
            @update:model-value="(value) => emit('update:sortBy', value as DiscoveryCandidateSortBy)"
          >
            <SelectTrigger class="w-[220px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem
                v-for="option in props.sort_options"
                :key="option.value"
                :value="option.value"
              >
                {{ option.label }}
              </SelectItem>
            </SelectContent>
          </Select>
          <Select
            :model-value="props.sort_order"
            @update:model-value="(value) => emit('update:sortOrder', value as DiscoverySortOrder)"
          >
            <SelectTrigger class="w-[140px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem
                v-for="option in props.sort_order_options"
                :key="option.value"
                :value="option.value"
              >
                {{ option.label }}
              </SelectItem>
            </SelectContent>
          </Select>
          <Button
            v-for="group in candidate_groups"
            :key="group"
            size="sm"
            variant="outline"
            @click="emit('clear-candidate-group', group)"
          >
            {{ t('discovery.clearCandidateGroup', { group }) }}
          </Button>
        </div>
      </div>
    </CardHeader>

    <CardContent>
      <div v-if="!selected_job" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.candidates.noJobSelected') }}
      </div>

      <div v-else-if="loading" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.candidates.loading') }}
      </div>

      <div v-else-if="candidates.length === 0" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.candidates.empty') }}
      </div>

      <div v-else class="space-y-3">
        <div v-for="candidate in candidates" :key="`${candidate.id}-${candidate.item_id || ''}`" class="rounded-lg border bg-white p-4">
          <div class="flex gap-4">
            <div class="h-24 w-24 shrink-0 overflow-hidden rounded border bg-slate-100">
              <img v-if="candidate.image_url" :src="candidate.image_url" class="h-full w-full object-cover" :alt="candidate.title" />
              <div v-else class="flex h-full w-full items-center justify-center text-xs text-slate-400">No Image</div>
            </div>

            <div class="min-w-0 flex-1 space-y-2">
              <div class="flex items-start justify-between gap-3">
                <div class="min-w-0">
                  <p class="truncate text-sm font-semibold text-slate-900">{{ candidate.title }}</p>
                  <p class="text-xs text-slate-500">
                    {{ t('discovery.candidates.seller') }}: {{ candidate.seller_nickname || candidate.seller_id || '-' }}
                  </p>
                  <p class="text-xs text-slate-500">
                    {{ t('discovery.columns.group') }}: {{ candidate.group_name }}
                  </p>
                </div>
                <div class="text-right">
                  <p class="text-sm font-semibold text-emerald-600">{{ formatPrice(candidate) }}</p>
                  <p class="text-xs text-slate-500">
                    {{ t('discovery.candidates.totalScore') }}: {{ candidate.score_total ?? '-' }}
                  </p>
                </div>
              </div>

              <div class="grid gap-2 text-xs text-slate-600 sm:grid-cols-4">
                <div>{{ t('discovery.candidates.wants') }}: {{ formatNumber(candidate.wants_count) }}</div>
                <div>{{ t('discovery.candidates.views') }}: {{ formatNumber(candidate.view_count) }}</div>
                <div>{{ t('discovery.candidates.feedback') }}: {{ formatNumber(candidate.seller_feedback_count) }}</div>
                <div>{{ t('discovery.candidates.sourceKeyword') }}: {{ candidate.source_keyword || '-' }}</div>
              </div>

              <p v-if="candidate.summary" class="text-xs text-slate-700">
                {{ t('discovery.candidates.summary') }}: {{ candidate.summary }}
              </p>

              <div class="grid gap-3 md:grid-cols-2">
                <div class="space-y-2">
                  <p class="text-xs font-semibold text-slate-500">{{ t('discovery.candidates.stage1Filters') }}</p>
                  <div class="flex flex-wrap gap-2 text-xs">
                    <span
                      v-for="item in candidateFilters(candidate).stage1"
                      :key="item.key"
                      class="rounded border px-2 py-0.5"
                      :class="filterStatusClass(item.status)"
                    >
                      {{ item.label }}: {{ item.actual }}<template v-if="item.expected"> / {{ item.expected }}</template>
                    </span>
                  </div>
                </div>
                <div class="space-y-2">
                  <p class="text-xs font-semibold text-slate-500">{{ t('discovery.candidates.stage2Filters') }}</p>
                  <div class="flex flex-wrap gap-2 text-xs">
                    <span
                      v-for="item in candidateFilters(candidate).stage2"
                      :key="item.key"
                      class="rounded border px-2 py-0.5"
                      :class="filterStatusClass(item.status)"
                    >
                      {{ item.label }}: {{ item.actual }}<template v-if="item.expected"> / {{ item.expected }}</template>
                    </span>
                  </div>
                </div>
              </div>

              <div v-if="scoreBreakdownEntries(candidate).length > 0" class="flex flex-wrap gap-2 text-xs">
                <span
                  v-for="[key, value] in scoreBreakdownEntries(candidate)"
                  :key="key"
                  class="rounded border bg-slate-50 px-2 py-0.5 text-slate-600"
                >
                  {{ key }}: {{ value }}
                </span>
              </div>

              <div class="flex flex-wrap gap-2">
                <Button
                  v-if="candidate.item_url"
                  as="a"
                  :href="candidate.item_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  size="sm"
                  variant="outline"
                >
                  {{ t('discovery.candidates.openItem') }}
                </Button>
                <Button size="sm" variant="outline" @click="toggleExpand(candidate)">
                  {{ expandedId === candidate.id ? t('common.collapse') : t('common.expand') }}
                </Button>
                <Button size="sm" variant="outline" @click="emit('extract-candidate-keywords', candidate.id)">
                  {{ t('discovery.candidates.extractKeywords') }}
                </Button>
                <Button size="sm" variant="destructive" @click="emit('delete-candidate', candidate.id)">
                  {{ t('discovery.delete') }}
                </Button>
              </div>
            </div>
          </div>

          <div v-if="expandedId === candidate.id" class="mt-4 grid gap-4 rounded border border-dashed bg-slate-50 p-4">
            <div class="grid gap-3 md:grid-cols-2">
              <div>
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.candidates.descriptionLabel') }}</p>
                <p class="mt-1 whitespace-pre-wrap text-sm text-slate-700">{{ candidate.description || '-' }}</p>
              </div>
              <div>
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.candidates.sellerHistorySummary') }}</p>
                <p class="mt-1 whitespace-pre-wrap text-sm text-slate-700">{{ sellerHistorySummary(candidate) }}</p>
              </div>
              <div class="md:col-span-2">
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.candidates.reasonLabel') }}</p>
                <pre class="mt-1 whitespace-pre-wrap rounded border bg-white p-3 text-xs text-slate-700">{{ JSON.stringify(candidate.reason_payload || {}, null, 2) }}</pre>
              </div>
              <div class="md:col-span-2" v-if="candidate.hard_filter_reason">
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.candidates.hardFilterReason') }}</p>
                <p class="mt-1 whitespace-pre-wrap text-sm text-rose-700">{{ candidate.hard_filter_reason }}</p>
              </div>
            </div>

            <div class="grid gap-3 md:grid-cols-2">
              <div class="space-y-2">
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.columns.group') }}</p>
                <Input
                  :model-value="getCandidateGroupName(candidate)"
                  @update:model-value="(value) => setCandidateGroupName(candidate, value)"
                />
              </div>
              <div class="space-y-2 md:col-span-2">
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.candidates.summaryEditLabel') }}</p>
                <Textarea
                  class="min-h-[100px]"
                  :model-value="getCandidateSummary(candidate)"
                  @update:model-value="(value) => setCandidateSummary(candidate, value)"
                />
              </div>
            </div>

            <div class="flex gap-2">
              <Button size="sm" @click="saveCandidate(candidate)">{{ t('common.save') }}</Button>
              <Button size="sm" variant="outline" @click="toggleExpand(candidate)">{{ t('common.cancel') }}</Button>
            </div>
          </div>
        </div>
      </div>
    </CardContent>
  </Card>
</template>
