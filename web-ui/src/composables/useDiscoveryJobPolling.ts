import { computed, onScopeDispose, ref } from 'vue'
import { getDiscoveryJob } from '@/api/discovery'
import type { DiscoveryJob, DiscoveryJobStatus } from '@/types/discovery.d.ts'

const POLL_INTERVAL_MS = 1200

function shouldContinuePolling(status: DiscoveryJobStatus) {
  return status === 'running'
}

export function useDiscoveryJobPolling() {
  const activeJob = ref<DiscoveryJob | null>(null)
  const pollingError = ref<Error | null>(null)
  const isPolling = ref(false)
  let pollTimer: ReturnType<typeof window.setTimeout> | null = null

  function clearTimer() {
    if (pollTimer === null) return
    window.clearTimeout(pollTimer)
    pollTimer = null
  }

  async function refreshJob() {
    if (!activeJob.value) return
    try {
      const nextJob = await getDiscoveryJob(activeJob.value.job_id)
      activeJob.value = nextJob
      pollingError.value = null
      if (!shouldContinuePolling(nextJob.status)) {
        isPolling.value = false
        clearTimer()
        return
      }
      scheduleNextPoll()
    } catch (error) {
      isPolling.value = false
      clearTimer()
      pollingError.value = error as Error
    }
  }

  function scheduleNextPoll() {
    clearTimer()
    pollTimer = window.setTimeout(() => {
      void refreshJob()
    }, POLL_INTERVAL_MS)
  }

  function beginPolling(job: DiscoveryJob) {
    activeJob.value = job
    pollingError.value = null
    if (!shouldContinuePolling(job.status)) {
      isPolling.value = false
      clearTimer()
      return
    }
    isPolling.value = true
    scheduleNextPoll()
  }

  function clearJob() {
    activeJob.value = null
    pollingError.value = null
    isPolling.value = false
    clearTimer()
  }

  onScopeDispose(clearJob)

  return {
    activeJob,
    pollingError,
    isPolling: computed(() => isPolling.value),
    beginPolling,
    clearJob,
    refreshJob,
  }
}
