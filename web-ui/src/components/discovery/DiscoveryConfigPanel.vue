<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import type { DiscoveryConfig } from '@/types/discovery.d.ts'

const { config, isLoading, isSaving } = defineProps<{
  config: DiscoveryConfig | null;
  isLoading: boolean;
  isSaving: boolean;
}>()

const emit = defineEmits<{
  (e: 'save'): void;
  (e: 'reset'): void;
}>()

const { t } = useI18n()
const itemWeightsTotal = computed(() => {
  if (!config?.weights?.item) return 0
  const { wants, virtual, copyable, demand, price } = config.weights.item
  return wants + virtual + copyable + demand + price
})

const sellerWeightsTotal = computed(() => {
  if (!config?.weights?.seller) return 0
  const { candidate_count, average_score, virtual_inventory, feedback_count } = config.weights.seller
  return candidate_count + average_score + virtual_inventory + feedback_count
})

const showItemWeightError = computed(() => itemWeightsTotal.value !== 100)
const showSellerWeightError = computed(() => sellerWeightsTotal.value !== 100)
const isSaveDisabled = computed(() => {
  return isLoading || isSaving || !config || showItemWeightError.value || showSellerWeightError.value
})
</script>

<template>
  <div class="rounded-lg border bg-white p-4 space-y-4">
    <div class="flex items-start justify-between gap-4">
      <div>
        <h2 class="text-lg font-semibold text-slate-900">{{ t('discovery.config.title') }}</h2>
        <p class="text-sm text-slate-500">{{ t('discovery.config.description') }}</p>
        <p class="text-xs text-slate-500 mt-2">{{ t('discovery.config.effectiveNotice') }}</p>
        <p class="text-xs text-slate-500">{{ t('discovery.config.queuedNotice') }}</p>
      </div>
      <div class="flex gap-2">
        <Button variant="outline" :disabled="isLoading || isSaving || !config" @click="emit('reset')">
          {{ t('discovery.config.reset') }}
        </Button>
        <Button :disabled="isSaveDisabled" @click="emit('save')">
          {{ isSaving ? t('common.saving') : t('common.save') }}
        </Button>
      </div>
    </div>

    <div v-if="isLoading && !config" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
      {{ t('common.loading') }}
    </div>

    <div v-else-if="config" class="space-y-4">
      <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <div class="space-y-1 md:col-span-2 xl:col-span-4">
          <h3 class="text-sm font-semibold text-slate-800">{{ t('discovery.config.coreThresholds') }}</h3>
        </div>

        <div class="grid gap-2">
          <Label>{{ t('discovery.config.candidateItemScoreMin') }}</Label>
          <Input v-model.number="config.thresholds.candidate_item_score_min" type="number" min="0" max="100" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.sellerMiningSourceScoreMin') }}</Label>
          <Input v-model.number="config.thresholds.seller_mining_source_score_min" type="number" min="0" max="100" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.candidateSellerScoreMin') }}</Label>
          <Input v-model.number="config.thresholds.candidate_seller_score_min" type="number" min="0" max="100" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.minPrice') }}</Label>
          <Input v-model.number="config.thresholds.min_price" type="number" min="0" step="0.01" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.minWants') }}</Label>
          <Input v-model.number="config.thresholds.min_wants" type="number" min="0" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.minViews') }}</Label>
          <Input v-model.number="config.thresholds.min_views" type="number" min="0" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.minSellerFeedbackCount') }}</Label>
          <Input v-model.number="config.thresholds.min_seller_feedback_count" type="number" min="0" />
        </div>
      </div>

      <div class="grid gap-4">
        <div class="space-y-1">
          <h3 class="text-sm font-semibold text-slate-800">{{ t('discovery.config.weightsTitle') }}</h3>
          <p class="text-xs text-slate-500">{{ t('discovery.config.weightsHint') }}<span class="font-semibold">100</span></p>
        </div>

        <div class="grid gap-2 md:grid-cols-2 xl:grid-cols-5">
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.wantsWeight') }}</Label>
            <Input v-model.number="config.weights.item.wants" type="number" min="0" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.virtualWeight') }}</Label>
            <Input v-model.number="config.weights.item.virtual" type="number" min="0" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.copyableWeight') }}</Label>
            <Input v-model.number="config.weights.item.copyable" type="number" min="0" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.demandWeight') }}</Label>
            <Input v-model.number="config.weights.item.demand" type="number" min="0" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.priceWeight') }}</Label>
            <Input v-model.number="config.weights.item.price" type="number" min="0" max="100" />
          </div>
        </div>

        <div class="text-xs text-slate-500 flex items-center gap-2">
          <span>{{ t('discovery.config.weightTotal') }} {{ itemWeightsTotal }}</span>
          <span v-if="showItemWeightError" class="text-rose-600">{{ t('discovery.config.weightTotalAlert') }}</span>
        </div>

        <div class="grid gap-2 md:grid-cols-2 xl:grid-cols-4">
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.candidateCountWeight') }}</Label>
            <Input v-model.number="config.weights.seller.candidate_count" type="number" min="0" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.averageScoreWeight') }}</Label>
            <Input v-model.number="config.weights.seller.average_score" type="number" min="0" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.virtualInventoryWeight') }}</Label>
            <Input v-model.number="config.weights.seller.virtual_inventory" type="number" min="0" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.feedbackWeight') }}</Label>
            <Input v-model.number="config.weights.seller.feedback_count" type="number" min="0" max="100" />
          </div>
        </div>

        <div class="text-xs text-slate-500 flex items-center gap-2">
          <span>{{ t('discovery.config.weightTotal') }} {{ sellerWeightsTotal }}</span>
          <span v-if="showSellerWeightError" class="text-rose-600">{{ t('discovery.config.weightTotalAlert') }}</span>
        </div>
      </div>

      <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <div class="space-y-1 md:col-span-2 xl:col-span-3">
          <h3 class="text-sm font-semibold text-slate-800">{{ t('discovery.config.limits') }}</h3>
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.pagesPerSeed') }}</Label>
          <Input v-model.number="config.limits.pages_per_seed" type="number" min="1" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.maxCandidatesPerSeed') }}</Label>
          <Input v-model.number="config.limits.max_candidates_per_seed" type="number" min="1" />
        </div>
        <div class="grid gap-2">
          <Label>{{ t('discovery.config.maxSellerItemsToScan') }}</Label>
          <Input v-model.number="config.limits.max_seller_items_to_scan" type="number" min="1" />
        </div>
      </div>

      <details class="rounded-md border border-slate-200 p-4">
        <summary class="cursor-pointer text-sm font-semibold text-slate-800">{{ t('discovery.config.advanced') }}</summary>
        <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-4 mt-4">
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.maxRetries') }}</Label>
            <Input v-model.number="config.ai.max_retries" type="number" min="1" max="10" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.maxConsecutiveFailures') }}</Label>
            <Input v-model.number="config.ai.max_consecutive_failures" type="number" min="1" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.maxFailureRatePercent') }}</Label>
            <Input v-model.number="config.ai.max_failure_rate_percent" type="number" min="1" max="100" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.minAttemptsForFailureRate') }}</Label>
            <Input v-model.number="config.ai.min_attempts_for_failure_rate" type="number" min="1" />
          </div>
          <div class="grid gap-2">
            <Label>{{ t('discovery.config.warningErrorMessageMaxItems') }}</Label>
            <Input v-model.number="config.ai.warning_error_message_max_items" type="number" min="1" max="50" />
          </div>
        </div>
      </details>
    </div>
  </div>
</template>
