<script setup lang="ts">
import { computed, reactive } from 'vue'
import { useI18n } from 'vue-i18n'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { toast } from '@/components/ui/toast'
import DiscoveryJobStatusBadge from '@/components/discovery/DiscoveryJobStatusBadge.vue'
import type { DiscoveryJob, DiscoveryJobCreateFormPayload } from '@/types/discovery.d.ts'

const props = defineProps<{
  jobs: DiscoveryJob[];
  selected_job_id: string | null;
  loading?: boolean;
  action_job_id?: string | null;
}>()

const emit = defineEmits<{
  (event: 'refresh'): void;
  (event: 'select', job_id: string): void;
  (event: 'create', payload: DiscoveryJobCreateFormPayload): void;
  (event: 'start', job: DiscoveryJob): void;
  (event: 'pause', job: DiscoveryJob): void;
  (event: 'resume', job: DiscoveryJob): void;
  (event: 'stop', job: DiscoveryJob): void;
  (event: 'delete', job: DiscoveryJob): void;
}>()

const { t } = useI18n()

const createForm = reactive({
  name: '',
  pages_per_seed: '',
  max_candidates_per_seed: '',
})

const isCreateDisabled = computed(() => {
  return !createForm.name.trim()
})

function parseOptionalPositiveInt(value: string | number | null | undefined): number | null {
  if (value == null) return null
  const trimmed = String(value).trim()
  if (!trimmed) return null
  const parsed = Number(trimmed)
  if (!Number.isInteger(parsed) || parsed <= 0) {
    throw new Error(`Invalid positive integer: ${value}`)
  }
  return parsed
}

function resetCreateForm() {
  createForm.name = ''
  createForm.pages_per_seed = ''
  createForm.max_candidates_per_seed = ''
}

function submitCreate() {
  try {
    const payload: DiscoveryJobCreateFormPayload = {
      name: createForm.name.trim(),
      pages_per_seed: parseOptionalPositiveInt(createForm.pages_per_seed),
      max_candidates_per_seed: parseOptionalPositiveInt(createForm.max_candidates_per_seed),
    }
    emit('create', payload)
    resetCreateForm()
  } catch (error) {
    toast({
      title: t('common.error'),
      description: error instanceof Error ? error.message : String(error),
      variant: 'destructive',
    })
  }
}

function formatDateTime(text: string) {
  const date = new Date(text)
  if (Number.isNaN(date.getTime())) return text
  return date.toLocaleString()
}

function isActionLocked(jobId: string) {
  if (!props.action_job_id) return false
  return props.action_job_id !== jobId
}

function canStart(job: DiscoveryJob) {
  return job.status === 'queued'
}

function canPause(job: DiscoveryJob) {
  return job.status === 'running'
}

function canResume(job: DiscoveryJob) {
  return job.status === 'paused'
}

function canStop(job: DiscoveryJob) {
  return job.status === 'running'
}

function canDelete(job: DiscoveryJob) {
  return job.status === 'queued' || job.status === 'completed' || job.status === 'failed'
}

function runtimeNumber(job: DiscoveryJob, key: string): number {
  const value = job.runtime_summary?.[key]
  return typeof value === 'number' ? value : 0
}

function runtimeReasons(job: DiscoveryJob): string[] {
  const groups = job.runtime_summary?.reject_reasons
  if (!groups || typeof groups !== 'object') return []
  const lines: string[] = []
  for (const [group, values] of Object.entries(groups as Record<string, Record<string, number>>)) {
    if (!values || typeof values !== 'object') continue
    for (const [reason, count] of Object.entries(values)) {
      lines.push(`${group}: ${reason} (${count})`)
    }
  }
  return lines.slice(0, 4)
}

function runtimeReasonsByGroup(job: DiscoveryJob, groupName: string): string[] {
  const groups = job.runtime_summary?.reject_reasons
  if (!groups || typeof groups !== 'object') return []
  const values = (groups as Record<string, Record<string, number>>)[groupName]
  if (!values || typeof values !== 'object') return []
  return Object.entries(values).map(([reason, count]) => `${reason} (${count})`)
}

function aiWarnings(job: DiscoveryJob): string[] {
  const summary: string[] = []
  const counts = job.runtime_summary
  if (!counts) return summary
  const aiCounters: Array<{ label: string; key: string }> = [
    { label: 'AI 请求失败', key: 'ai_request_fail_count' },
    { label: 'AI JSON 解析失败', key: 'ai_json_parse_fail_count' },
    { label: 'AI 校验失败', key: 'ai_schema_invalid_count' },
    { label: '已修复 summary', key: 'ai_repair_success_count' },
    { label: '跳过的候选', key: 'ai_skipped_item_count' },
    { label: '卖家 AI 失败', key: 'seller_ai_request_fail_count' },
    { label: '卖家 AI 校验失败', key: 'seller_ai_schema_invalid_count' },
  ]
  for (const counter of aiCounters) {
    const value = counts[counter.key]
    if (typeof value === 'number' && value > 0) {
      summary.push(`${counter.label} ${value}`)
    }
  }
  return summary
}
</script>

<template>
  <Card>
    <CardHeader>
      <CardTitle>{{ t('discovery.jobs.title') }}</CardTitle>
      <CardDescription>{{ t('discovery.jobs.description') }}</CardDescription>
    </CardHeader>

    <CardContent class="space-y-4">
      <div class="grid gap-3 md:grid-cols-[1fr_140px_180px_auto_auto]">
        <Input v-model="createForm.name" :placeholder="t('discovery.jobs.createNamePlaceholder')" />
        <Input v-model="createForm.pages_per_seed" type="number" min="1" :placeholder="t('discovery.jobs.pagesPerSeed')" />
        <Input
          v-model="createForm.max_candidates_per_seed"
          type="number"
          min="1"
          :placeholder="t('discovery.jobs.maxCandidatesPerSeed')"
        />
        <Button :disabled="loading" variant="outline" @click="emit('refresh')">{{ t('discovery.jobs.refresh') }}</Button>
        <Button :disabled="loading || isCreateDisabled" @click="submitCreate">{{ t('discovery.jobs.create') }}</Button>
      </div>

      <div class="rounded-md border bg-white overflow-hidden">
        <table class="w-full text-sm">
          <thead class="bg-slate-50 text-slate-600">
            <tr>
              <th class="text-left p-3">{{ t('discovery.jobs.columns.name') }}</th>
              <th class="text-left p-3">{{ t('discovery.jobs.columns.status') }}</th>
              <th class="text-left p-3">{{ t('discovery.jobs.columns.seeds') }}</th>
              <th class="text-left p-3">{{ t('discovery.jobs.columns.candidates') }}</th>
              <th class="text-left p-3">{{ t('discovery.jobs.columns.created') }}</th>
              <th class="text-right p-3">{{ t('discovery.jobs.columns.actions') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in jobs" :key="job.job_id" class="border-t" :class="{ 'bg-slate-50': selected_job_id === job.job_id }">
              <td class="p-3">
                <div class="font-medium text-slate-900">{{ job.job_name }}</div>
                <div class="text-xs text-slate-500">{{ job.job_id }}</div>
                <div class="mt-1 text-xs text-slate-500">
                  搜索页 {{ runtimeNumber(job, 'search_page_success_count') }} / 商品 {{ runtimeNumber(job, 'search_items_seen') }} / 候选 {{ runtimeNumber(job, 'accepted_count') }}
                </div>
                <div class="text-xs text-slate-500">
                  第一阶段淘汰 {{ runtimeNumber(job, 'stage1_reject_count') }} / 第二阶段评分淘汰 {{ runtimeNumber(job, 'score_reject_count') }}
                </div>
                <div class="text-xs text-amber-700" v-if="runtimeNumber(job, 'search_risk_block_count') || runtimeNumber(job, 'search_login_redirect_count') || runtimeNumber(job, 'search_invalid_payload_count')">
                  风控 {{ runtimeNumber(job, 'search_risk_block_count') }} · 登录跳转 {{ runtimeNumber(job, 'search_login_redirect_count') }} · 结构异常 {{ runtimeNumber(job, 'search_invalid_payload_count') }}
                </div>
                <div class="text-xs text-rose-700" v-if="runtimeReasons(job).length > 0">{{ runtimeReasons(job).join('；') }}</div>
                <div class="text-xs text-sky-700" v-if="runtimeReasonsByGroup(job, 'stage1').length > 0">
                  第一阶段：{{ runtimeReasonsByGroup(job, 'stage1').join('；') }}
                </div>
                <div class="text-xs text-violet-700" v-if="runtimeReasonsByGroup(job, 'stage2').length > 0">
                  第二阶段：{{ runtimeReasonsByGroup(job, 'stage2').join('；') }}
                </div>
                <div class="text-xs text-violet-700" v-else-if="runtimeReasonsByGroup(job, 'score').length > 0">
                  第二阶段：{{ runtimeReasonsByGroup(job, 'score').join('；') }}
                </div>
                <div class="text-xs text-amber-700" v-if="aiWarnings(job).length > 0">
                  {{ aiWarnings(job).join(' · ') }}
                </div>
              </td>
              <td class="p-3"><DiscoveryJobStatusBadge :status="job.status" /></td>
              <td class="p-3">{{ job.seed_count }}</td>
              <td class="p-3">{{ job.candidate_count }}</td>
              <td class="p-3 text-xs text-slate-600">{{ formatDateTime(job.created_at) }}</td>
              <td class="p-3 text-right space-x-2">
                <Button size="sm" variant="outline" @click="emit('select', job.job_id)">{{ t('discovery.jobs.select') }}</Button>
                <Button
                  v-if="canStart(job)"
                  size="sm"
                  :disabled="loading || isActionLocked(job.job_id)"
                  @click="emit('start', job)"
                >
                  {{ t('discovery.jobs.start') }}
                </Button>
                <Button
                  v-if="canPause(job)"
                  size="sm"
                  variant="secondary"
                  :disabled="loading || isActionLocked(job.job_id)"
                  @click="emit('pause', job)"
                >
                  {{ t('discovery.jobs.pause') }}
                </Button>
                <Button
                  v-if="canResume(job)"
                  size="sm"
                  variant="secondary"
                  :disabled="loading || isActionLocked(job.job_id)"
                  @click="emit('resume', job)"
                >
                  {{ t('discovery.jobs.resume') }}
                </Button>
                <Button
                  v-if="canStop(job)"
                  size="sm"
                  variant="destructive"
                  :disabled="loading || isActionLocked(job.job_id)"
                  @click="emit('stop', job)"
                >
                  {{ t('discovery.jobs.stop') }}
                </Button>
                <Button
                  v-if="canDelete(job)"
                  size="sm"
                  variant="destructive"
                  :disabled="loading || isActionLocked(job.job_id)"
                  @click="emit('delete', job)"
                >
                  {{ t('discovery.delete') }}
                </Button>
              </td>
            </tr>
            <tr v-if="jobs.length === 0">
              <td colspan="6" class="p-6 text-center text-slate-500">{{ t('discovery.jobs.empty') }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </CardContent>
  </Card>
</template>
