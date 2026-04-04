<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Badge } from '@/components/ui/badge'
import type { DiscoveryJobStatus } from '@/types/discovery.d.ts'

const props = defineProps<{
  status: DiscoveryJobStatus
}>()

const { t } = useI18n()

const meta = computed(() => {
  if (props.status === 'completed') {
    return { variant: 'default' as const, label: t('discovery.jobs.status.completed') }
  }
  if (props.status === 'failed') {
    return { variant: 'destructive' as const, label: t('discovery.jobs.status.failed') }
  }
  if (props.status === 'running') {
    return { variant: 'secondary' as const, label: t('discovery.jobs.status.running') }
  }
  if (props.status === 'paused') {
    return { variant: 'outline' as const, label: t('discovery.jobs.status.paused') }
  }
  return { variant: 'outline' as const, label: t('discovery.jobs.status.queued') }
})
</script>

<template>
  <Badge :variant="meta.variant">{{ meta.label }}</Badge>
</template>
