<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import type {
  DiscoveryCandidateSeller,
  DiscoveryJob,
  DiscoverySellerSortBy,
  DiscoverySortOption,
  DiscoverySortOrder,
} from '@/types/discovery.d.ts'

const props = defineProps<{
  selected_job: DiscoveryJob | null;
  sellers: DiscoveryCandidateSeller[];
  seller_groups: string[];
  sort_by: DiscoverySellerSortBy;
  sort_order: DiscoverySortOrder;
  sort_options: DiscoverySortOption<DiscoverySellerSortBy>[];
  sort_order_options: DiscoverySortOption<DiscoverySortOrder>[];
  loading?: boolean;
}>()

const emit = defineEmits<{
  (e: 'update-seller', payload: { id: number; data: { group_name?: string } }): void
  (e: 'delete-seller', id: number): void
  (e: 'extract-seller-keywords', id: number): void
  (e: 'clear-seller-group', group_name: string): void
  (e: 'update:sortBy', value: DiscoverySellerSortBy): void
  (e: 'update:sortOrder', value: DiscoverySortOrder): void
}>()

const { t } = useI18n()
const expandedId = ref<number | null>(null)
const editCache = reactive<Record<number, { group_name: string }>>({})

const sortedSellers = computed(() => props.sellers)

function formatScore(value: number | null | undefined): string {
  if (value == null) return '-'
  return String(value)
}

function scoreBreakdownEntries(seller: DiscoveryCandidateSeller) {
  return Object.entries(seller.score_breakdown || {})
}

function ensureCache(seller: DiscoveryCandidateSeller) {
  if (!editCache[seller.id]) {
    editCache[seller.id] = {
      group_name: seller.group_name,
    }
  }
}

function toggleExpand(seller: DiscoveryCandidateSeller) {
  if (expandedId.value === seller.id) {
    expandedId.value = null
    return
  }
  ensureCache(seller)
  expandedId.value = seller.id
}

function saveSeller(seller: DiscoveryCandidateSeller) {
  ensureCache(seller)
  const cache = editCache[seller.id]
  if (!cache) return
  emit('update-seller', { id: seller.id, data: { group_name: cache.group_name } })
}

function sellerSourceSummary(seller: DiscoveryCandidateSeller): string {
  const sourceCandidateIds = seller.raw_payload?.source_candidate_ids as unknown[] | undefined
  if (Array.isArray(sourceCandidateIds) && sourceCandidateIds.length > 0) {
    return `${t('discovery.sellers.sourceCandidateCount')}: ${sourceCandidateIds.length}`
  }
  return '-'
}

function getSellerEditCache(seller: DiscoveryCandidateSeller) {
  ensureCache(seller)
  return editCache[seller.id]
}

function getSellerGroupName(seller: DiscoveryCandidateSeller): string {
  return getSellerEditCache(seller)?.group_name || ''
}

function setSellerGroupName(seller: DiscoveryCandidateSeller, value: string | number) {
  const cache = getSellerEditCache(seller)
  if (!cache) return
  cache.group_name = String(value)
}
</script>

<template>
  <Card>
    <CardHeader>
      <div class="flex items-start justify-between gap-4">
        <div>
          <CardTitle>{{ t('discovery.sellers.title') }}</CardTitle>
          <CardDescription>
            <template v-if="selected_job">
              {{ t('discovery.sellers.descriptionWithJob', { job: selected_job.job_name }) }}
            </template>
            <template v-else>
              {{ t('discovery.sellers.descriptionNoJob') }}
            </template>
          </CardDescription>
        </div>
        <div v-if="selected_job" class="flex flex-wrap items-center gap-2">
          <span class="text-sm text-slate-500">{{ t('discovery.sort.label') }}</span>
          <Select
            :model-value="props.sort_by"
            @update:model-value="(value) => emit('update:sortBy', value as DiscoverySellerSortBy)"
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
            v-for="group in seller_groups"
            :key="group"
            size="sm"
            variant="outline"
            @click="emit('clear-seller-group', group)"
          >
            {{ t('discovery.clearSellerGroup', { group }) }}
          </Button>
        </div>
      </div>
    </CardHeader>

    <CardContent>
      <div v-if="!selected_job" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.sellers.noJobSelected') }}
      </div>

      <div v-else-if="loading" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.sellers.loading') }}
      </div>

      <div v-else-if="sortedSellers.length === 0" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.sellers.empty') }}
      </div>

      <div v-else class="space-y-3">
        <div v-for="seller in sortedSellers" :key="seller.id" class="rounded-lg border bg-white p-4">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <p class="truncate text-sm font-semibold text-slate-900">{{ seller.seller_nickname || seller.seller_id }}</p>
              <p class="text-xs text-slate-500">{{ t('discovery.sellers.sellerId') }}: {{ seller.seller_id }}</p>
              <p class="text-xs text-slate-500">{{ t('discovery.columns.group') }}: {{ seller.group_name }}</p>
            </div>
            <div class="text-right">
              <p class="text-sm font-semibold text-emerald-600">
                {{ t('discovery.sellers.totalScore') }}: {{ formatScore(seller.score_total) }}
              </p>
              <p class="text-xs text-slate-500">
                {{ t('discovery.sellers.avgCandidateScore') }}: {{ formatScore(seller.average_candidate_score) }}
              </p>
            </div>
          </div>

          <div class="mt-2 grid gap-2 text-xs text-slate-600 sm:grid-cols-4">
            <div>{{ t('discovery.sellers.candidateCount') }}: {{ seller.candidate_item_count }}</div>
            <div>{{ t('discovery.sellers.virtualCount') }}: {{ seller.virtual_item_count }}</div>
            <div>{{ t('discovery.sellers.feedbackCount') }}: {{ seller.feedback_count }}</div>
            <div>
              <a
                v-if="seller.seller_url"
                class="text-blue-600 hover:underline"
                :href="seller.seller_url"
                target="_blank"
                rel="noopener noreferrer"
              >
                {{ t('discovery.sellers.openProfile') }}
              </a>
              <span v-else>-</span>
            </div>
          </div>

          <p v-if="seller.summary" class="mt-2 text-xs text-slate-700">
            {{ t('discovery.sellers.summary') }}: {{ seller.summary }}
          </p>

          <div v-if="scoreBreakdownEntries(seller).length > 0" class="mt-2 flex flex-wrap gap-2 text-xs">
            <span
              v-for="[key, value] in scoreBreakdownEntries(seller)"
              :key="key"
              class="rounded border bg-slate-50 px-2 py-0.5 text-slate-600"
            >
              {{ key }}: {{ value }}
            </span>
          </div>

          <div class="mt-3 flex flex-wrap gap-2">
            <Button size="sm" variant="outline" @click="toggleExpand(seller)">
              {{ expandedId === seller.id ? t('common.collapse') : t('common.expand') }}
            </Button>
            <Button size="sm" variant="outline" @click="emit('extract-seller-keywords', seller.id)">
              {{ t('discovery.sellers.extractKeywords') }}
            </Button>
            <Button size="sm" variant="destructive" @click="emit('delete-seller', seller.id)">
              {{ t('discovery.delete') }}
            </Button>
          </div>

          <div v-if="expandedId === seller.id" class="mt-4 grid gap-4 rounded border border-dashed bg-slate-50 p-4">
            <div class="grid gap-3 md:grid-cols-2">
              <div>
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.sellers.themeSummaryLabel') }}</p>
                <p class="mt-1 whitespace-pre-wrap text-sm text-slate-700">{{ seller.theme_summary || '-' }}</p>
              </div>
              <div>
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.sellers.sourceSummaryLabel') }}</p>
                <p class="mt-1 whitespace-pre-wrap text-sm text-slate-700">{{ sellerSourceSummary(seller) }}</p>
              </div>
              <div class="md:col-span-2">
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.sellers.summary') }}</p>
                <pre class="mt-1 whitespace-pre-wrap rounded border bg-white p-3 text-xs text-slate-700">{{ seller.summary || '-' }}</pre>
              </div>
            </div>

            <div class="grid gap-3 md:grid-cols-2">
              <div class="space-y-2">
                <p class="text-xs font-semibold text-slate-500">{{ t('discovery.columns.group') }}</p>
                <Input
                  :model-value="getSellerGroupName(seller)"
                  @update:model-value="(value) => setSellerGroupName(seller, value)"
                />
              </div>
            </div>

            <div class="flex gap-2">
              <Button size="sm" @click="saveSeller(seller)">{{ t('common.save') }}</Button>
              <Button size="sm" variant="outline" @click="toggleExpand(seller)">{{ t('common.cancel') }}</Button>
            </div>
          </div>
        </div>
      </div>
    </CardContent>
  </Card>
</template>
