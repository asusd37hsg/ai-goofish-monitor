<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { toast } from '@/components/ui/toast'
import DiscoveryCandidateList from '@/components/discovery/DiscoveryCandidateList.vue'
import DiscoveryConfigPanel from '@/components/discovery/DiscoveryConfigPanel.vue'
import DiscoveryJobPanel from '@/components/discovery/DiscoveryJobPanel.vue'
import DiscoverySellerList from '@/components/discovery/DiscoverySellerList.vue'
import { Checkbox } from '@/components/ui/checkbox'
import { useDiscoveryJobPolling } from '@/composables/useDiscoveryJobPolling'
import {
  createBlacklistKeyword,
  createDiscoveryJob,
  deleteDiscoveryJob,
  createSeedKeyword,
  deleteBlacklistKeyword,
  deleteBlacklistKeywordGroup,
  deleteDiscoveryCandidate,
  deleteDiscoveryCandidateGroup,
  deleteDiscoverySeller,
  deleteDiscoverySellerGroup,
  deletePendingKeyword,
  deletePendingKeywordGroup,
  deleteSeedKeyword,
  deleteSeedKeywordGroup,
  downloadBlacklistKeywordExport,
  downloadSeedKeywordExport,
  extractDiscoveryCandidateKeywords,
  extractDiscoverySellerKeywords,
  getDiscoveryConfig,
  importPendingKeywordToSeeds,
  importBlacklistKeywords,
  importSeedKeywords,
  listBlacklistKeywordGroups,
  listBlacklistKeywords,
  listDiscoveryCandidateGroups,
  listDiscoveryJobCandidates,
  listDiscoveryJobSellers,
  listDiscoveryJobs,
  listDiscoverySellerGroups,
  listPendingKeywordGroups,
  listPendingKeywords,
  listSeedKeywordGroups,
  listSeedKeywords,
  pauseDiscoveryJob,
  resumeDiscoveryJob,
  startDiscoveryJob,
  stopDiscoveryJob,
  updateDiscoveryCandidate,
  updateDiscoveryConfig,
  updateDiscoverySeller,
  updatePendingKeyword,
  updateBlacklistKeyword,
  updateSeedKeyword,
} from '@/api/discovery'
import type {
  DiscoveryBlacklistKeywordRecord,
  DiscoveryBlacklistScoreBehavior,
  DiscoveryBlacklistSearchBehavior,
  DiscoveryCandidateItem,
  DiscoveryCandidateSortBy,
  DiscoveryCandidateSeller,
  DiscoveryConfig,
  DiscoveryJob,
  DiscoveryJobCreateFormPayload,
  DiscoveryPendingKeyword,
  DiscoverySellerSortBy,
  DiscoverySeedKeywordRecord,
  DiscoverySortOption,
  DiscoverySortOrder,
} from '@/types/discovery.d.ts'

type KeywordTab = 'seed' | 'blacklist'
type EnabledFilter = 'all' | 'enabled' | 'disabled'

type JobAction = 'start' | 'pause' | 'resume' | 'stop'

const { t } = useI18n()
const activeTab = ref<KeywordTab>('seed')
const loading = ref(false)
const jobsLoading = ref(false)
const candidatesLoading = ref(false)
const sellersLoading = ref(false)
const actionJobId = ref<string | null>(null)
const discoveryConfigLoading = ref(false)
const discoveryConfigSaving = ref(false)

const seedKeywords = ref<DiscoverySeedKeywordRecord[]>([])
const blacklistKeywords = ref<DiscoveryBlacklistKeywordRecord[]>([])
const seedGroups = ref<string[]>([])
const blacklistGroups = ref<string[]>([])

const discoveryJobs = ref<DiscoveryJob[]>([])
const selectedJobId = ref<string | null>(null)
const discoveryCandidates = ref<DiscoveryCandidateItem[]>([])
const discoverySellers = ref<DiscoveryCandidateSeller[]>([])
const candidateGroups = ref<string[]>([])
const sellerGroups = ref<string[]>([])
const allPendingKeywords = ref<DiscoveryPendingKeyword[]>([])
const pendingKeywordGroups = ref<string[]>([])
const pendingKeywordGroupFilter = ref('')
const selectedPendingKeywordIds = ref<number[]>([])
const discoveryConfig = ref<DiscoveryConfig | null>(null)
const savedDiscoveryConfig = ref<DiscoveryConfig | null>(null)

const seedGroupFilter = ref('')
const blacklistGroupFilter = ref('')
const seedEnabledFilter = ref<EnabledFilter>('all')
const blacklistEnabledFilter = ref<EnabledFilter>('all')

const isSeedDialogOpen = ref(false)
const isBlacklistDialogOpen = ref(false)
const isImportDialogOpen = ref(false)
const isDeleteDialogOpen = ref(false)
const isGroupDeleteDialogOpen = ref(false)
const isPendingKeywordEditDialogOpen = ref(false)
const isDiscoveryJobDeleteDialogOpen = ref(false)

const editingSeed = ref<DiscoverySeedKeywordRecord | null>(null)
const editingBlacklist = ref<DiscoveryBlacklistKeywordRecord | null>(null)
const deleteTarget = ref<{ tab: KeywordTab; id: number } | null>(null)
const deleteGroupTarget = ref<{ tab: KeywordTab; group_name: string } | null>(null)
const discoveryJobDeleteTarget = ref<DiscoveryJob | null>(null)
const importTarget = ref<KeywordTab>('seed')
const editingPendingKeyword = ref<DiscoveryPendingKeyword | null>(null)

const seedForm = reactive({
  keyword: '',
  group_name: '',
  enabled: true,
  notes: '',
})

const blacklistForm = reactive({
  keyword: '',
  group_name: '',
  enabled: true,
  notes: '',
  search_behavior: 'exclude' as DiscoveryBlacklistSearchBehavior,
  score_behavior: 'reject' as DiscoveryBlacklistScoreBehavior,
})

const importForm = reactive({
  group_name: '',
  text: '',
  enabled: true,
  notes: '',
  search_behavior: 'exclude' as DiscoveryBlacklistSearchBehavior,
  score_behavior: 'reject' as DiscoveryBlacklistScoreBehavior,
})

const pendingKeywordForm = reactive({
  keyword: '',
  group_name: '',
  enabled: true,
  notes: '',
})

const behaviorOptions = {
  search: ['exclude', 'deprioritize'] as DiscoveryBlacklistSearchBehavior[],
  score: ['reject', 'penalize'] as DiscoveryBlacklistScoreBehavior[],
}

const { activeJob, pollingError, beginPolling, clearJob } = useDiscoveryJobPolling()

const candidateSortBy = ref<DiscoveryCandidateSortBy>('created_at')
const candidateSortOrder = ref<DiscoverySortOrder>('desc')
const sellerSortBy = ref<DiscoverySellerSortBy>('score_total')
const sellerSortOrder = ref<DiscoverySortOrder>('desc')

const candidateSortOptions = computed<DiscoverySortOption<DiscoveryCandidateSortBy>[]>(() => [
  { value: 'created_at', label: t('discovery.candidates.sortByCreatedAt') },
  { value: 'score_total', label: t('discovery.candidates.sortByScore') },
  { value: 'price', label: t('discovery.candidates.sortByPrice') },
  { value: 'wants_count', label: t('discovery.candidates.sortByWants') },
  { value: 'view_count', label: t('discovery.candidates.sortByViews') },
  { value: 'seller_feedback_count', label: t('discovery.candidates.sortByFeedback') },
])

const sellerSortOptions = computed<DiscoverySortOption<DiscoverySellerSortBy>[]>(() => [
  { value: 'created_at', label: t('discovery.sellers.sortByCreatedAt') },
  { value: 'score_total', label: t('discovery.sellers.sortByScore') },
  { value: 'average_candidate_score', label: t('discovery.sellers.sortByAvgScore') },
  { value: 'candidate_item_count', label: t('discovery.sellers.sortByCandidateCount') },
  { value: 'virtual_item_count', label: t('discovery.sellers.sortByVirtualCount') },
  { value: 'feedback_count', label: t('discovery.sellers.sortByFeedback') },
])

const sortOrderOptions = computed<DiscoverySortOption<DiscoverySortOrder>[]>(() => [
  { value: 'desc', label: t('discovery.sort.desc') },
  { value: 'asc', label: t('discovery.sort.asc') },
])

function updateCandidateSortBy(value: DiscoveryCandidateSortBy) {
  candidateSortBy.value = value
}

function updateCandidateSortOrder(value: DiscoverySortOrder) {
  candidateSortOrder.value = value
}

function updateSellerSortBy(value: DiscoverySellerSortBy) {
  sellerSortBy.value = value
}

function updateSellerSortOrder(value: DiscoverySortOrder) {
  sellerSortOrder.value = value
}

const selectedJob = computed(() => {
  if (!selectedJobId.value) return null
  const fromList = discoveryJobs.value.find((job) => job.job_id === selectedJobId.value)
  if (fromList) return fromList
  if (activeJob.value && activeJob.value.job_id === selectedJobId.value) return activeJob.value
  return null
})

function normalizeErrorMessage(error: unknown): string {
  if (error instanceof Error) return error.message
  return String(error)
}

function cloneDiscoveryConfig(config: DiscoveryConfig): DiscoveryConfig {
  return JSON.parse(JSON.stringify(config)) as DiscoveryConfig
}

function toEnabledValue(filter: EnabledFilter): boolean | null {
  if (filter === 'all') return null
  return filter === 'enabled'
}

const pendingKeywords = computed(() => {
  if (!pendingKeywordGroupFilter.value) return allPendingKeywords.value
  return allPendingKeywords.value.filter((item) => item.group_name === pendingKeywordGroupFilter.value)
})

function resetSeedForm() {
  editingSeed.value = null
  seedForm.keyword = ''
  seedForm.group_name = seedGroupFilter.value || seedGroups.value[0] || ''
  seedForm.enabled = true
  seedForm.notes = ''
}

function resetBlacklistForm() {
  editingBlacklist.value = null
  blacklistForm.keyword = ''
  blacklistForm.group_name = blacklistGroupFilter.value || blacklistGroups.value[0] || ''
  blacklistForm.enabled = true
  blacklistForm.notes = ''
  blacklistForm.search_behavior = 'exclude'
  blacklistForm.score_behavior = 'reject'
}

function resetImportForm(tab: KeywordTab) {
  importTarget.value = tab
  importForm.group_name = tab === 'seed'
    ? (seedGroupFilter.value || seedGroups.value[0] || '')
    : (blacklistGroupFilter.value || blacklistGroups.value[0] || '')
  importForm.text = ''
  importForm.enabled = true
  importForm.notes = ''
  importForm.search_behavior = 'exclude'
  importForm.score_behavior = 'reject'
}

async function loadGroups() {
  const [nextSeedGroups, nextBlacklistGroups] = await Promise.all([
    listSeedKeywordGroups(),
    listBlacklistKeywordGroups(),
  ])
  seedGroups.value = nextSeedGroups
  blacklistGroups.value = nextBlacklistGroups
}

async function loadSeedKeywords() {
  seedKeywords.value = await listSeedKeywords({
    group_name: seedGroupFilter.value || undefined,
    enabled: toEnabledValue(seedEnabledFilter.value),
  })
}

async function loadBlacklistKeywords() {
  blacklistKeywords.value = await listBlacklistKeywords({
    group_name: blacklistGroupFilter.value || undefined,
    enabled: toEnabledValue(blacklistEnabledFilter.value),
  })
}

async function loadDiscoveryJobs() {
  jobsLoading.value = true
  try {
    const nextJobs = await listDiscoveryJobs()
    discoveryJobs.value = nextJobs

    if (nextJobs.length === 0) {
      selectedJobId.value = null
      clearJob()
      return
    }

    if (!selectedJobId.value || !nextJobs.some((job) => job.job_id === selectedJobId.value)) {
      selectedJobId.value = nextJobs[0]?.job_id ?? null
    }

    const selected = nextJobs.find((job) => job.job_id === selectedJobId.value)
    if (selected) beginPolling(selected)
  } finally {
    jobsLoading.value = false
  }
}

async function loadDiscoveryCandidates(jobId: string | null = selectedJobId.value) {
  if (!jobId) {
    discoveryCandidates.value = []
    candidateGroups.value = []
    return
  }
  candidatesLoading.value = true
  try {
    const [items, groups] = await Promise.all([
      listDiscoveryJobCandidates(jobId, {
        group_name: undefined,
        sort_by: candidateSortBy.value,
        sort_order: candidateSortOrder.value,
      }),
      listDiscoveryCandidateGroups(jobId),
    ])
    discoveryCandidates.value = items
    candidateGroups.value = groups
  } finally {
    candidatesLoading.value = false
  }
}

async function loadDiscoverySellers(jobId: string | null = selectedJobId.value) {
  if (!jobId) {
    discoverySellers.value = []
    sellerGroups.value = []
    return
  }
  sellersLoading.value = true
  try {
    const [items, groups] = await Promise.all([
      listDiscoveryJobSellers(jobId, {
        group_name: undefined,
        sort_by: sellerSortBy.value,
        sort_order: sellerSortOrder.value,
      }),
      listDiscoverySellerGroups(jobId),
    ])
    discoverySellers.value = items
    sellerGroups.value = groups
  } finally {
    sellersLoading.value = false
  }
}

async function loadPendingKeywords(jobId: string | null = selectedJobId.value) {
  if (!jobId) {
    allPendingKeywords.value = []
    pendingKeywordGroups.value = []
    selectedPendingKeywordIds.value = []
    return
  }
  const [items, groupsResponse] = await Promise.all([
    listPendingKeywords(jobId),
    listPendingKeywordGroups(jobId),
  ])
  allPendingKeywords.value = items
  pendingKeywordGroups.value = groupsResponse.groups || []
  selectedPendingKeywordIds.value = selectedPendingKeywordIds.value.filter((id) => items.some((item) => item.id === id))
}

async function loadDiscoveryConfigState() {
  discoveryConfigLoading.value = true
  try {
    const nextConfig = await getDiscoveryConfig()
    discoveryConfig.value = cloneDiscoveryConfig(nextConfig)
    savedDiscoveryConfig.value = cloneDiscoveryConfig(nextConfig)
  } finally {
    discoveryConfigLoading.value = false
  }
}

async function refreshAll() {
  loading.value = true
  try {
    await Promise.all([
      loadDiscoveryConfigState(),
      loadGroups(),
      loadSeedKeywords(),
      loadBlacklistKeywords(),
      loadDiscoveryJobs(),
    ])
    await Promise.all([
      loadDiscoveryCandidates(selectedJobId.value),
      loadDiscoverySellers(selectedJobId.value),
      loadPendingKeywords(selectedJobId.value),
    ])
  } catch (error) {
    toast({
      title: t('common.error'),
      description: normalizeErrorMessage(error),
      variant: 'destructive',
    })
  } finally {
    loading.value = false
  }
}

watch([seedGroupFilter, seedEnabledFilter], () => {
  loadSeedKeywords().catch((error) => {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  })
})

watch([blacklistGroupFilter, blacklistEnabledFilter], () => {
  loadBlacklistKeywords().catch((error) => {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  })
})

watch([candidateSortBy, candidateSortOrder], () => {
  loadDiscoveryCandidates().catch((error) => {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  })
})

watch([sellerSortBy, sellerSortOrder], () => {
  loadDiscoverySellers().catch((error) => {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  })
})

watch(selectedJobId, (nextJobId) => {
  if (!nextJobId) {
    discoveryCandidates.value = []
    discoverySellers.value = []
    candidateGroups.value = []
    sellerGroups.value = []
    allPendingKeywords.value = []
    pendingKeywordGroups.value = []
    selectedPendingKeywordIds.value = []
    clearJob()
    return
  }
  const selected = discoveryJobs.value.find((job) => job.job_id === nextJobId)
  if (selected) {
    beginPolling(selected)
  }
  Promise.all([
    loadDiscoveryCandidates(nextJobId),
    loadDiscoverySellers(nextJobId),
    loadPendingKeywords(nextJobId),
  ]).catch((error) => {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  })
})

watch(activeJob, (nextJob) => {
  if (!nextJob) return
  const index = discoveryJobs.value.findIndex((job) => job.job_id === nextJob.job_id)
  if (index >= 0) {
    discoveryJobs.value[index] = nextJob
  }
  if (selectedJobId.value === nextJob.job_id && (nextJob.status === 'completed' || nextJob.status === 'failed')) {
    Promise.all([
      loadDiscoveryCandidates(nextJob.job_id),
      loadDiscoverySellers(nextJob.job_id),
      loadPendingKeywords(nextJob.job_id),
    ]).catch((error) => {
      toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
    })
  }
})

watch(pollingError, (error) => {
  if (!error) return
  toast({ title: t('common.error'), description: error.message, variant: 'destructive' })
})

function openSeedCreateDialog() {
  resetSeedForm()
  isSeedDialogOpen.value = true
}

function openBlacklistCreateDialog() {
  resetBlacklistForm()
  isBlacklistDialogOpen.value = true
}

function openSeedEditDialog(item: DiscoverySeedKeywordRecord) {
  editingSeed.value = item
  seedForm.keyword = item.keyword
  seedForm.group_name = item.group_name
  seedForm.enabled = item.enabled
  seedForm.notes = item.notes || ''
  isSeedDialogOpen.value = true
}

function openBlacklistEditDialog(item: DiscoveryBlacklistKeywordRecord) {
  editingBlacklist.value = item
  blacklistForm.keyword = item.keyword
  blacklistForm.group_name = item.group_name
  blacklistForm.enabled = item.enabled
  blacklistForm.notes = item.notes || ''
  blacklistForm.search_behavior = item.search_behavior
  blacklistForm.score_behavior = item.score_behavior
  isBlacklistDialogOpen.value = true
}

function openImportDialog(tab: KeywordTab) {
  resetImportForm(tab)
  isImportDialogOpen.value = true
}

function openDeleteDialog(tab: KeywordTab, id: number) {
  deleteTarget.value = { tab, id }
  isDeleteDialogOpen.value = true
}

function openDeleteGroupDialog(tab: KeywordTab, group_name: string) {
  deleteGroupTarget.value = { tab, group_name }
  isGroupDeleteDialogOpen.value = true
}

function openDiscoveryJobDeleteDialog(job: DiscoveryJob) {
  discoveryJobDeleteTarget.value = job
  isDiscoveryJobDeleteDialogOpen.value = true
}

function openPendingKeywordEditDialog(item: DiscoveryPendingKeyword) {
  editingPendingKeyword.value = item
  pendingKeywordForm.keyword = item.keyword
  pendingKeywordForm.group_name = item.group_name
  pendingKeywordForm.enabled = item.enabled
  pendingKeywordForm.notes = item.notes || ''
  isPendingKeywordEditDialogOpen.value = true
}

async function submitSeedForm() {
  try {
    if (editingSeed.value) {
      await updateSeedKeyword(editingSeed.value.id, { ...seedForm })
      toast({ title: t('discovery.toasts.seedUpdated') })
    } else {
      await createSeedKeyword({ ...seedForm })
      toast({ title: t('discovery.toasts.seedCreated') })
    }
    isSeedDialogOpen.value = false
    await refreshAll()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function submitBlacklistForm() {
  try {
    if (editingBlacklist.value) {
      await updateBlacklistKeyword(editingBlacklist.value.id, { ...blacklistForm })
      toast({ title: t('discovery.toasts.blacklistUpdated') })
    } else {
      await createBlacklistKeyword({ ...blacklistForm })
      toast({ title: t('discovery.toasts.blacklistCreated') })
    }
    isBlacklistDialogOpen.value = false
    await refreshAll()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function submitImport() {
  try {
    if (importTarget.value === 'seed') {
      await importSeedKeywords({
        text: importForm.text,
        group_name: importForm.group_name,
        enabled: importForm.enabled,
        notes: importForm.notes || null,
      })
      toast({ title: t('discovery.toasts.seedImported') })
    } else {
      await importBlacklistKeywords({
        text: importForm.text,
        group_name: importForm.group_name,
        enabled: importForm.enabled,
        notes: importForm.notes || null,
        search_behavior: importForm.search_behavior,
        score_behavior: importForm.score_behavior,
      })
      toast({ title: t('discovery.toasts.blacklistImported') })
    }
    isImportDialogOpen.value = false
    await refreshAll()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function confirmDelete() {
  if (!deleteTarget.value) return
  try {
    if (deleteTarget.value.tab === 'seed') {
      await deleteSeedKeyword(deleteTarget.value.id)
    } else {
      await deleteBlacklistKeyword(deleteTarget.value.id)
    }
    toast({ title: t('discovery.toasts.deleted') })
    isDeleteDialogOpen.value = false
    deleteTarget.value = null
    await refreshAll()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function confirmGroupDelete() {
  if (!deleteGroupTarget.value) return
  try {
    if (deleteGroupTarget.value.tab === 'seed') {
      await deleteSeedKeywordGroup(deleteGroupTarget.value.group_name)
    } else {
      await deleteBlacklistKeywordGroup(deleteGroupTarget.value.group_name)
    }
    toast({ title: t('discovery.toasts.groupCleared') })
    isGroupDeleteDialogOpen.value = false
    deleteGroupTarget.value = null
    await refreshAll()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

function exportCurrent(tab: KeywordTab) {
  if (tab === 'seed') {
    downloadSeedKeywordExport({
      group_name: seedGroupFilter.value || undefined,
      enabled: toEnabledValue(seedEnabledFilter.value),
    })
    return
  }
  downloadBlacklistKeywordExport({
    group_name: blacklistGroupFilter.value || undefined,
    enabled: toEnabledValue(blacklistEnabledFilter.value),
  })
}

function onSelectJob(jobId: string) {
  selectedJobId.value = jobId
}

async function onCreateJob(payload: DiscoveryJobCreateFormPayload) {
  try {
    const requestPayload = {
      name: payload.name,
    }

    const limits: { pages_per_seed?: number; max_candidates_per_seed?: number } = {}
    if (payload.pages_per_seed != null) limits.pages_per_seed = payload.pages_per_seed
    if (payload.max_candidates_per_seed != null) limits.max_candidates_per_seed = payload.max_candidates_per_seed

    const created = await createDiscoveryJob({
      ...requestPayload,
      ...(Object.keys(limits).length > 0 ? { config_overrides: { limits } } : {}),
    })
    toast({ title: t('discovery.toasts.jobCreated') })
    await loadDiscoveryJobs()
    selectedJobId.value = created.job_id
    await Promise.all([
      loadDiscoveryCandidates(created.job_id),
      loadDiscoverySellers(created.job_id),
    ])
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function runJobAction(job: DiscoveryJob, action: JobAction) {
  actionJobId.value = job.job_id
  try {
    let updated: DiscoveryJob
    if (action === 'start') {
      updated = await startDiscoveryJob(job.job_id)
    } else if (action === 'pause') {
      updated = await pauseDiscoveryJob(job.job_id)
      toast({ title: t('discovery.toasts.jobPauseRequested') })
    } else if (action === 'resume') {
      updated = await resumeDiscoveryJob(job.job_id)
      toast({ title: t('discovery.toasts.jobResumed') })
    } else {
      updated = await stopDiscoveryJob(job.job_id)
      toast({ title: t('discovery.toasts.jobStopRequested') })
    }

    selectedJobId.value = updated.job_id
    beginPolling(updated)
    if (action === 'start') {
      if (updated.status === 'failed') {
        toast({
          title: t('common.error'),
          description: updated.error_message || t('common.error'),
          variant: 'destructive',
        })
      } else {
        toast({ title: t('discovery.toasts.jobStarted') })
      }
    }
    await loadDiscoveryJobs()
    await Promise.all([
      loadDiscoveryCandidates(updated.job_id),
      loadDiscoverySellers(updated.job_id),
      loadPendingKeywords(updated.job_id),
    ])
  } catch (error) {
    await loadDiscoveryJobs().catch(() => undefined)
    await Promise.all([
      loadDiscoveryCandidates(selectedJobId.value),
      loadDiscoverySellers(selectedJobId.value),
      loadPendingKeywords(selectedJobId.value),
    ]).catch(() => undefined)
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  } finally {
    actionJobId.value = null
  }
}

function resetDiscoveryConfigForm() {
  if (!savedDiscoveryConfig.value) return
  discoveryConfig.value = cloneDiscoveryConfig(savedDiscoveryConfig.value)
}

async function saveDiscoveryConfigForm() {
  if (!discoveryConfig.value) return
  discoveryConfigSaving.value = true
  try {
    const saved = await updateDiscoveryConfig(discoveryConfig.value)
    discoveryConfig.value = cloneDiscoveryConfig(saved)
    savedDiscoveryConfig.value = cloneDiscoveryConfig(saved)
    toast({ title: t('discovery.toasts.configSaved') })
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  } finally {
    discoveryConfigSaving.value = false
  }
}

async function confirmDiscoveryJobDelete() {
  if (!discoveryJobDeleteTarget.value) return
  const jobId = discoveryJobDeleteTarget.value.job_id
  try {
    await deleteDiscoveryJob(jobId)
    toast({ title: t('discovery.toasts.jobDeleted') })
    isDiscoveryJobDeleteDialogOpen.value = false
    discoveryJobDeleteTarget.value = null
    if (selectedJobId.value === jobId) {
      selectedJobId.value = null
      clearJob()
      discoveryCandidates.value = []
      discoverySellers.value = []
      candidateGroups.value = []
      sellerGroups.value = []
      allPendingKeywords.value = []
      pendingKeywordGroups.value = []
      selectedPendingKeywordIds.value = []
    }
    await loadDiscoveryJobs()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onUpdateCandidate(payload: { id: number; data: { group_name?: string; summary?: string | null } }) {
  try {
    await updateDiscoveryCandidate(payload.id, payload.data)
    toast({ title: t('discovery.toasts.candidateUpdated') })
    await loadDiscoveryCandidates()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onDeleteCandidate(id: number) {
  try {
    await deleteDiscoveryCandidate(id)
    toast({ title: t('discovery.toasts.candidateDeleted') })
    await Promise.all([loadDiscoveryCandidates(), loadPendingKeywords()])
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onExtractCandidateKeywords(id: number) {
  try {
    const result = await extractDiscoveryCandidateKeywords(id)
    toast({ title: t('discovery.toasts.candidateKeywordsExtracted', { count: result.created_count }) })
    await loadPendingKeywords()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onClearCandidateGroup(groupName: string) {
  if (!selectedJobId.value) return
  try {
    await deleteDiscoveryCandidateGroup(selectedJobId.value, groupName)
    toast({ title: t('discovery.toasts.candidateGroupCleared') })
    await loadDiscoveryCandidates()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onUpdateSeller(payload: { id: number; data: { group_name?: string } }) {
  try {
    await updateDiscoverySeller(payload.id, payload.data)
    toast({ title: t('discovery.toasts.sellerUpdated') })
    await loadDiscoverySellers()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onDeleteSeller(id: number) {
  try {
    await deleteDiscoverySeller(id)
    toast({ title: t('discovery.toasts.sellerDeleted') })
    await Promise.all([loadDiscoverySellers(), loadPendingKeywords()])
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onExtractSellerKeywords(id: number) {
  try {
    const result = await extractDiscoverySellerKeywords(id)
    toast({ title: t('discovery.toasts.sellerKeywordsExtracted', { count: result.created_count }) })
    await loadPendingKeywords()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onClearSellerGroup(groupName: string) {
  if (!selectedJobId.value) return
  try {
    await deleteDiscoverySellerGroup(selectedJobId.value, groupName)
    toast({ title: t('discovery.toasts.sellerGroupCleared') })
    await loadDiscoverySellers()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

function togglePendingKeywordSelection(id: number, checked: boolean | 'indeterminate') {
  const isChecked = checked === true
  if (isChecked) {
    if (!selectedPendingKeywordIds.value.includes(id)) {
      selectedPendingKeywordIds.value = [...selectedPendingKeywordIds.value, id]
    }
    return
  }
  selectedPendingKeywordIds.value = selectedPendingKeywordIds.value.filter((current) => current !== id)
}

async function submitPendingKeywordForm() {
  if (!editingPendingKeyword.value) return
  try {
    await updatePendingKeyword(editingPendingKeyword.value.id, {
      keyword: pendingKeywordForm.keyword,
      group_name: pendingKeywordForm.group_name,
      enabled: pendingKeywordForm.enabled,
      notes: pendingKeywordForm.notes || null,
    })
    toast({ title: t('discovery.toasts.pendingKeywordUpdated') })
    isPendingKeywordEditDialogOpen.value = false
    editingPendingKeyword.value = null
    await loadPendingKeywords()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onDeletePendingKeyword(id: number) {
  try {
    await deletePendingKeyword(id)
    toast({ title: t('discovery.toasts.pendingKeywordDeleted') })
    await loadPendingKeywords()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onClearPendingKeywordGroup() {
  if (!selectedJobId.value || !pendingKeywordGroupFilter.value) return
  try {
    await deletePendingKeywordGroup(selectedJobId.value, pendingKeywordGroupFilter.value)
    toast({ title: t('discovery.toasts.pendingGroupCleared') })
    pendingKeywordGroupFilter.value = ''
    await loadPendingKeywords()
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

async function onImportPendingKeywordsToSeeds() {
  if (selectedPendingKeywordIds.value.length === 0) return
  try {
    const result = await importPendingKeywordToSeeds({ ids: selectedPendingKeywordIds.value })
    toast({
      title: t('discovery.toasts.pendingImported', {
        count: result.imported_count,
        skipped: result.skipped_count,
      }),
    })
    selectedPendingKeywordIds.value = []
    await Promise.all([loadPendingKeywords(), loadSeedKeywords(), loadGroups()])
  } catch (error) {
    toast({ title: t('common.error'), description: normalizeErrorMessage(error), variant: 'destructive' })
  }
}

onMounted(refreshAll)
</script>

<template>
  <div class="space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-bold text-gray-800">{{ t('discovery.title') }}</h1>
        <p class="text-sm text-gray-500 mt-1">{{ t('discovery.description') }}</p>
      </div>
      <Button :disabled="loading" @click="refreshAll">{{ t('common.refresh') }}</Button>
    </div>

    <DiscoveryJobPanel
      :jobs="discoveryJobs"
      :selected_job_id="selectedJobId"
      :loading="jobsLoading"
      :action_job_id="actionJobId"
      @refresh="loadDiscoveryJobs"
      @select="onSelectJob"
      @create="onCreateJob"
      @start="(job) => runJobAction(job, 'start')"
      @pause="(job) => runJobAction(job, 'pause')"
      @resume="(job) => runJobAction(job, 'resume')"
      @stop="(job) => runJobAction(job, 'stop')"
      @delete="openDiscoveryJobDeleteDialog"
    />

    <DiscoveryConfigPanel
      :config="discoveryConfig"
      :is-loading="discoveryConfigLoading"
      :is-saving="discoveryConfigSaving"
      @save="saveDiscoveryConfigForm"
      @reset="resetDiscoveryConfigForm"
    />

    <DiscoveryCandidateList
      :selected_job="selectedJob"
      :candidates="discoveryCandidates"
      :candidate_groups="candidateGroups"
      :sort_by="candidateSortBy"
      :sort_order="candidateSortOrder"
      :sort_options="candidateSortOptions"
      :sort_order_options="sortOrderOptions"
      :loading="candidatesLoading"
      @update:sort-by="updateCandidateSortBy"
      @update:sort-order="updateCandidateSortOrder"
      @update-candidate="onUpdateCandidate"
      @delete-candidate="onDeleteCandidate"
      @extract-candidate-keywords="onExtractCandidateKeywords"
      @clear-candidate-group="onClearCandidateGroup"
    />

    <DiscoverySellerList
      :selected_job="selectedJob"
      :sellers="discoverySellers"
      :seller_groups="sellerGroups"
      :sort_by="sellerSortBy"
      :sort_order="sellerSortOrder"
      :sort_options="sellerSortOptions"
      :sort_order_options="sortOrderOptions"
      :loading="sellersLoading"
      @update:sort-by="updateSellerSortBy"
      @update:sort-order="updateSellerSortOrder"
      @update-seller="onUpdateSeller"
      @delete-seller="onDeleteSeller"
      @extract-seller-keywords="onExtractSellerKeywords"
      @clear-seller-group="onClearSellerGroup"
    />

    <div class="rounded-lg border bg-white p-4 space-y-4">
      <div class="flex items-center justify-between gap-4">
        <div>
          <h2 class="text-lg font-semibold text-slate-900">{{ t('discovery.pendingKeywords.title') }}</h2>
          <p class="text-sm text-slate-500">{{ t('discovery.pendingKeywords.description') }}</p>
        </div>
        <div class="flex flex-wrap gap-2">
          <Select v-model="pendingKeywordGroupFilter">
            <SelectTrigger class="w-[180px]"><SelectValue :placeholder="t('discovery.groupFilter')" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="">{{ t('common.all') }}</SelectItem>
              <SelectItem v-for="group in pendingKeywordGroups" :key="group" :value="group">{{ group }}</SelectItem>
            </SelectContent>
          </Select>
          <Button
            variant="destructive"
            :disabled="!pendingKeywordGroupFilter"
            @click="onClearPendingKeywordGroup"
          >
            {{ t('discovery.pendingKeywords.clearGroup') }}
          </Button>
          <Button
            :disabled="selectedPendingKeywordIds.length === 0"
            @click="onImportPendingKeywordsToSeeds"
          >
            {{ t('discovery.pendingKeywords.importSelected') }}
          </Button>
        </div>
      </div>

      <div v-if="!selectedJob" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.pendingKeywords.noJobSelected') }}
      </div>
      <div v-else-if="pendingKeywords.length === 0" class="rounded-md border border-dashed p-6 text-sm text-slate-500">
        {{ t('discovery.pendingKeywords.empty') }}
      </div>
      <div v-else class="overflow-x-auto rounded border">
        <table class="w-full text-sm">
          <thead class="bg-slate-50 text-slate-600">
            <tr>
              <th class="w-12 p-3"></th>
              <th class="p-3 text-left">{{ t('discovery.columns.keyword') }}</th>
              <th class="p-3 text-left">{{ t('discovery.columns.group') }}</th>
              <th class="p-3 text-left">{{ t('discovery.columns.notes') }}</th>
              <th class="p-3 text-left">{{ t('discovery.pendingKeywords.source') }}</th>
              <th class="p-3 text-right">{{ t('discovery.columns.actions') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in pendingKeywords" :key="item.id" class="border-t">
              <td class="p-3">
                <Checkbox
                  :model-value="selectedPendingKeywordIds.includes(item.id)"
                  @update:model-value="(value) => togglePendingKeywordSelection(item.id, value)"
                />
              </td>
              <td class="p-3 font-medium">{{ item.keyword }}</td>
              <td class="p-3">{{ item.group_name }}</td>
              <td class="p-3">{{ item.notes || '-' }}</td>
              <td class="p-3">{{ item.source_type }} / {{ item.source_record_type || '-' }}</td>
              <td class="p-3 text-right space-x-2">
                <Button size="sm" variant="outline" @click="openPendingKeywordEditDialog(item)">{{ t('discovery.edit') }}</Button>
                <Button size="sm" variant="destructive" @click="onDeletePendingKeyword(item.id)">{{ t('discovery.delete') }}</Button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <Tabs v-model="activeTab">
      <TabsList class="grid w-full grid-cols-2 mb-6">
        <TabsTrigger value="seed">{{ t('discovery.seedTab') }}</TabsTrigger>
        <TabsTrigger value="blacklist">{{ t('discovery.blacklistTab') }}</TabsTrigger>
      </TabsList>

      <TabsContent value="seed" class="space-y-4">
        <div class="flex flex-wrap items-center gap-3">
          <Select v-model="seedGroupFilter">
            <SelectTrigger class="w-[180px]"><SelectValue :placeholder="t('discovery.groupFilter')" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="">{{ t('common.all') }}</SelectItem>
              <SelectItem v-for="group in seedGroups" :key="group" :value="group">{{ group }}</SelectItem>
            </SelectContent>
          </Select>
          <Select v-model="seedEnabledFilter">
            <SelectTrigger class="w-[160px]"><SelectValue :placeholder="t('discovery.enabledFilter')" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{{ t('common.all') }}</SelectItem>
              <SelectItem value="enabled">{{ t('common.enabled') }}</SelectItem>
              <SelectItem value="disabled">{{ t('common.disabled') }}</SelectItem>
            </SelectContent>
          </Select>
          <Button @click="openSeedCreateDialog">{{ t('discovery.addSeed') }}</Button>
          <Button variant="outline" @click="openImportDialog('seed')">{{ t('discovery.import') }}</Button>
          <Button variant="outline" @click="exportCurrent('seed')">{{ t('discovery.export') }}</Button>
          <Button variant="destructive" :disabled="!seedGroupFilter" @click="openDeleteGroupDialog('seed', seedGroupFilter)">
            {{ t('discovery.clearGroup') }}
          </Button>
        </div>

        <div class="rounded-md border bg-white overflow-hidden">
          <table class="w-full text-sm">
            <thead class="bg-slate-50 text-slate-600">
              <tr>
                <th class="text-left p-3">{{ t('discovery.columns.keyword') }}</th>
                <th class="text-left p-3">{{ t('discovery.columns.group') }}</th>
                <th class="text-left p-3">{{ t('discovery.columns.enabled') }}</th>
                <th class="text-left p-3">{{ t('discovery.columns.notes') }}</th>
                <th class="text-right p-3">{{ t('discovery.columns.actions') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in seedKeywords" :key="item.id" class="border-t">
                <td class="p-3 font-medium">{{ item.keyword }}</td>
                <td class="p-3">{{ item.group_name }}</td>
                <td class="p-3">{{ item.enabled ? t('common.enabled') : t('common.disabled') }}</td>
                <td class="p-3">{{ item.notes || '-' }}</td>
                <td class="p-3 text-right space-x-2">
                  <Button variant="outline" size="sm" @click="openSeedEditDialog(item)">{{ t('discovery.edit') }}</Button>
                  <Button variant="destructive" size="sm" @click="openDeleteDialog('seed', item.id)">{{ t('discovery.delete') }}</Button>
                </td>
              </tr>
              <tr v-if="seedKeywords.length === 0">
                <td colspan="5" class="p-6 text-center text-slate-500">{{ t('common.empty') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </TabsContent>

      <TabsContent value="blacklist" class="space-y-4">
        <div class="flex flex-wrap items-center gap-3">
          <Select v-model="blacklistGroupFilter">
            <SelectTrigger class="w-[180px]"><SelectValue :placeholder="t('discovery.groupFilter')" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="">{{ t('common.all') }}</SelectItem>
              <SelectItem v-for="group in blacklistGroups" :key="group" :value="group">{{ group }}</SelectItem>
            </SelectContent>
          </Select>
          <Select v-model="blacklistEnabledFilter">
            <SelectTrigger class="w-[160px]"><SelectValue :placeholder="t('discovery.enabledFilter')" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{{ t('common.all') }}</SelectItem>
              <SelectItem value="enabled">{{ t('common.enabled') }}</SelectItem>
              <SelectItem value="disabled">{{ t('common.disabled') }}</SelectItem>
            </SelectContent>
          </Select>
          <Button @click="openBlacklistCreateDialog">{{ t('discovery.addBlacklist') }}</Button>
          <Button variant="outline" @click="openImportDialog('blacklist')">{{ t('discovery.import') }}</Button>
          <Button variant="outline" @click="exportCurrent('blacklist')">{{ t('discovery.export') }}</Button>
          <Button variant="destructive" :disabled="!blacklistGroupFilter" @click="openDeleteGroupDialog('blacklist', blacklistGroupFilter)">
            {{ t('discovery.clearGroup') }}
          </Button>
        </div>

        <div class="rounded-md border bg-white overflow-hidden">
          <table class="w-full text-sm">
            <thead class="bg-slate-50 text-slate-600">
              <tr>
                <th class="text-left p-3">{{ t('discovery.columns.keyword') }}</th>
                <th class="text-left p-3">{{ t('discovery.columns.group') }}</th>
                <th class="text-left p-3">{{ t('discovery.columns.enabled') }}</th>
                <th class="text-left p-3">{{ t('discovery.columns.behavior') }}</th>
                <th class="text-left p-3">{{ t('discovery.columns.notes') }}</th>
                <th class="text-right p-3">{{ t('discovery.columns.actions') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in blacklistKeywords" :key="item.id" class="border-t">
                <td class="p-3 font-medium">{{ item.keyword }}</td>
                <td class="p-3">{{ item.group_name }}</td>
                <td class="p-3">{{ item.enabled ? t('common.enabled') : t('common.disabled') }}</td>
                <td class="p-3">{{ item.search_behavior }} / {{ item.score_behavior }}</td>
                <td class="p-3">{{ item.notes || '-' }}</td>
                <td class="p-3 text-right space-x-2">
                  <Button variant="outline" size="sm" @click="openBlacklistEditDialog(item)">{{ t('discovery.edit') }}</Button>
                  <Button variant="destructive" size="sm" @click="openDeleteDialog('blacklist', item.id)">{{ t('discovery.delete') }}</Button>
                </td>
              </tr>
              <tr v-if="blacklistKeywords.length === 0">
                <td colspan="6" class="p-6 text-center text-slate-500">{{ t('common.empty') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </TabsContent>
    </Tabs>

    <Dialog v-model:open="isSeedDialogOpen">
      <DialogContent class="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>{{ editingSeed ? t('discovery.seedEdit') : t('discovery.seedCreate') }}</DialogTitle>
          <DialogDescription>{{ t('discovery.seedFormDescription') }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-4">
          <Input v-model="seedForm.keyword" :placeholder="t('discovery.columns.keyword')" />
          <Input v-model="seedForm.group_name" :placeholder="t('discovery.columns.group')" />
          <div class="flex items-center gap-2">
            <Switch v-model="seedForm.enabled" />
            <span class="text-sm">{{ t('common.enabled') }}</span>
          </div>
          <Textarea v-model="seedForm.notes" :placeholder="t('discovery.columns.notes')" />
        </div>
        <DialogFooter>
          <Button variant="outline" @click="isSeedDialogOpen = false">{{ t('common.cancel') }}</Button>
          <Button @click="submitSeedForm">{{ t('common.save') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <Dialog v-model:open="isBlacklistDialogOpen">
      <DialogContent class="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>{{ editingBlacklist ? t('discovery.blacklistEdit') : t('discovery.blacklistCreate') }}</DialogTitle>
          <DialogDescription>{{ t('discovery.blacklistFormDescription') }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-4">
          <Input v-model="blacklistForm.keyword" :placeholder="t('discovery.columns.keyword')" />
          <Input v-model="blacklistForm.group_name" :placeholder="t('discovery.columns.group')" />
          <Select v-model="blacklistForm.search_behavior">
            <SelectTrigger><SelectValue :placeholder="t('discovery.blacklistSearchBehavior')" /></SelectTrigger>
            <SelectContent>
              <SelectItem v-for="item in behaviorOptions.search" :key="item" :value="item">{{ item }}</SelectItem>
            </SelectContent>
          </Select>
          <Select v-model="blacklistForm.score_behavior">
            <SelectTrigger><SelectValue :placeholder="t('discovery.blacklistScoreBehavior')" /></SelectTrigger>
            <SelectContent>
              <SelectItem v-for="item in behaviorOptions.score" :key="item" :value="item">{{ item }}</SelectItem>
            </SelectContent>
          </Select>
          <div class="flex items-center gap-2">
            <Switch v-model="blacklistForm.enabled" />
            <span class="text-sm">{{ t('common.enabled') }}</span>
          </div>
          <Textarea v-model="blacklistForm.notes" :placeholder="t('discovery.columns.notes')" />
        </div>
        <DialogFooter>
          <Button variant="outline" @click="isBlacklistDialogOpen = false">{{ t('common.cancel') }}</Button>
          <Button @click="submitBlacklistForm">{{ t('common.save') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <Dialog v-model:open="isImportDialogOpen">
      <DialogContent class="sm:max-w-[680px]">
        <DialogHeader>
          <DialogTitle>{{ importTarget === 'seed' ? t('discovery.seedImport') : t('discovery.blacklistImport') }}</DialogTitle>
          <DialogDescription>{{ t('discovery.importDescription') }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-4">
          <Input v-model="importForm.group_name" :placeholder="t('discovery.columns.group')" />
          <Textarea v-model="importForm.text" class="min-h-[220px]" :placeholder="t('discovery.importPlaceholder')" />
          <Input v-model="importForm.notes" :placeholder="t('discovery.columns.notes')" />
          <div v-if="importTarget === 'blacklist'" class="grid gap-4">
            <Select v-model="importForm.search_behavior">
              <SelectTrigger><SelectValue :placeholder="t('discovery.blacklistSearchBehavior')" /></SelectTrigger>
              <SelectContent>
                <SelectItem v-for="item in behaviorOptions.search" :key="item" :value="item">{{ item }}</SelectItem>
              </SelectContent>
            </Select>
            <Select v-model="importForm.score_behavior">
              <SelectTrigger><SelectValue :placeholder="t('discovery.blacklistScoreBehavior')" /></SelectTrigger>
              <SelectContent>
                <SelectItem v-for="item in behaviorOptions.score" :key="item" :value="item">{{ item }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="flex items-center gap-2">
            <Switch v-model="importForm.enabled" />
            <span class="text-sm">{{ t('common.enabled') }}</span>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="isImportDialogOpen = false">{{ t('common.cancel') }}</Button>
          <Button @click="submitImport">{{ t('discovery.import') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <Dialog v-model:open="isDeleteDialogOpen">
      <DialogContent class="sm:max-w-[420px]">
        <DialogHeader>
          <DialogTitle>{{ t('discovery.deleteTitle') }}</DialogTitle>
          <DialogDescription>{{ t('discovery.deleteDescription') }}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" @click="isDeleteDialogOpen = false">{{ t('common.cancel') }}</Button>
          <Button variant="destructive" @click="confirmDelete">{{ t('discovery.delete') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <Dialog v-model:open="isGroupDeleteDialogOpen">
      <DialogContent class="sm:max-w-[420px]">
        <DialogHeader>
          <DialogTitle>{{ t('discovery.clearGroupTitle') }}</DialogTitle>
          <DialogDescription>
            {{ deleteGroupTarget ? t('discovery.clearGroupDescription', { group: deleteGroupTarget.group_name }) : '' }}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" @click="isGroupDeleteDialogOpen = false">{{ t('common.cancel') }}</Button>
          <Button variant="destructive" @click="confirmGroupDelete">{{ t('discovery.clearGroup') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <Dialog v-model:open="isDiscoveryJobDeleteDialogOpen">
      <DialogContent class="sm:max-w-[420px]">
        <DialogHeader>
          <DialogTitle>{{ t('discovery.jobs.deleteTitle') }}</DialogTitle>
          <DialogDescription>
            {{
              discoveryJobDeleteTarget
                ? t('discovery.jobs.deleteDescription', { job: discoveryJobDeleteTarget.job_name })
                : ''
            }}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" @click="isDiscoveryJobDeleteDialogOpen = false">{{ t('common.cancel') }}</Button>
          <Button variant="destructive" @click="confirmDiscoveryJobDelete">{{ t('discovery.delete') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <Dialog v-model:open="isPendingKeywordEditDialogOpen">
      <DialogContent class="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>{{ t('discovery.pendingKeywords.editTitle') }}</DialogTitle>
          <DialogDescription>{{ t('discovery.pendingKeywords.editDescription') }}</DialogDescription>
        </DialogHeader>
        <div class="grid gap-4">
          <Input v-model="pendingKeywordForm.keyword" :placeholder="t('discovery.columns.keyword')" />
          <Input v-model="pendingKeywordForm.group_name" :placeholder="t('discovery.columns.group')" />
          <div class="flex items-center gap-2">
            <Switch v-model="pendingKeywordForm.enabled" />
            <span class="text-sm">{{ t('common.enabled') }}</span>
          </div>
          <Textarea v-model="pendingKeywordForm.notes" :placeholder="t('discovery.columns.notes')" />
        </div>
        <DialogFooter>
          <Button variant="outline" @click="isPendingKeywordEditDialogOpen = false">{{ t('common.cancel') }}</Button>
          <Button @click="submitPendingKeywordForm">{{ t('common.save') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
