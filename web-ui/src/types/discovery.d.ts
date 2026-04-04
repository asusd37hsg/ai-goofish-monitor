export type DiscoveryBlacklistSearchBehavior = 'exclude' | 'deprioritize';
export type DiscoveryBlacklistScoreBehavior = 'reject' | 'penalize';

export type DiscoveryJobStatus = 'queued' | 'running' | 'paused' | 'completed' | 'failed';
export type DiscoveryRecordStatus = 'pending' | 'approved' | 'rejected' | 'deleted' | 'imported';

export interface DiscoveryConfig {
  enabled: boolean;
  thresholds: {
    candidate_item_score_min: number;
    candidate_seller_score_min: number;
    seller_mining_source_score_min: number;
    min_price: number;
    min_wants: number;
    min_views: number;
    min_seller_feedback_count: number;
  };
  weights: {
    item: {
      wants: number;
      virtual: number;
      copyable: number;
      demand: number;
      price: number;
    };
    seller: {
      candidate_count: number;
      average_score: number;
      virtual_inventory: number;
      feedback_count: number;
    };
  };
  levels: {
    item: {
      virtual: {
        clear: number;
        probable: number;
        no: number;
      };
      copyable: {
        full: number;
        partial: number;
        no: number;
      };
    };
  };
  bands: {
    item: {
      wants: Array<{ min?: number | null; max?: number | null; score: number }>;
      views: Array<{ min?: number | null; max?: number | null; score: number }>;
      price: Array<{ min?: number | null; max?: number | null; score: number }>;
    };
    seller: {
      candidate_count: Array<{ min?: number | null; max?: number | null; score: number }>;
      average_score: Array<{ min?: number | null; max?: number | null; score: number }>;
      virtual_inventory_share: Array<{ min?: number | null; max?: number | null; score: number }>;
      feedback_count: Array<{ min?: number | null; max?: number | null; score: number }>;
    };
  };
  limits: {
    pages_per_seed: number;
    max_candidates_per_seed: number;
    max_seller_items_to_scan: number;
    extracted_keywords_per_item: number;
  };
  groups: {
    seed_keyword_group_name: string;
    blacklist_keyword_group_name: string;
    pending_keyword_group_name: string;
    job_group_name_prefix: string;
  };
  crawler: {
    warmup_homepage: boolean;
    anti_detection_enabled: boolean;
    risk_guard_enabled: boolean;
    use_payload_has_next_page: boolean;
    search_entry_delay_min: number;
    search_entry_delay_max: number;
    page_turn_delay_min: number;
    page_turn_delay_max: number;
    detail_entry_delay_min: number;
    detail_entry_delay_max: number;
  };
  rotation: {
    account_enabled: boolean;
    account_mode: string;
    account_state_dir: string;
    account_retry_limit: number;
    account_blacklist_ttl_sec: number;
    proxy_enabled: boolean;
    proxy_mode: string;
    proxy_pool: string;
    proxy_retry_limit: number;
    proxy_blacklist_ttl_sec: number;
  };
  ai: {
    max_retries: number;
    retry_backoff_ms: number;
    max_consecutive_failures: number;
    max_failure_rate_percent: number;
    warning_error_message_max_items: number;
    allow_summary_repair: boolean;
  };
}

export interface DiscoveryRuntimeSummary {
  search_page_success_count?: number;
  search_page_empty_count?: number;
  search_items_seen?: number;
  search_risk_block_count?: number;
  search_login_redirect_count?: number;
  search_invalid_payload_count?: number;
  pagination_stop_count?: number;
  detail_fetch_attempt_count?: number;
  detail_fetch_success_count?: number;
  detail_fetch_fail_count?: number;
  stage1_reject_count?: number;
  ai_reject_count?: number;
  score_reject_count?: number;
  ai_request_fail_count?: number;
  ai_json_parse_fail_count?: number;
  ai_schema_invalid_count?: number;
  ai_repair_success_count?: number;
  ai_skipped_item_count?: number;
  seller_ai_request_fail_count?: number;
  seller_ai_schema_invalid_count?: number;
  accepted_count?: number;
  reject_reasons?: Record<string, Record<string, number>>;
  [key: string]: unknown;
}

export interface DiscoveryKeywordRecord {
  id: number;
  keyword: string;
  normalized_keyword: string;
  group_name: string;
  enabled: boolean;
  record_status: string;
  source_type: string;
  source_ref?: string | null;
  notes?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DiscoverySeedKeywordRecord extends DiscoveryKeywordRecord {}

export interface DiscoveryBlacklistKeywordRecord extends DiscoveryKeywordRecord {
  search_behavior: DiscoveryBlacklistSearchBehavior;
  score_behavior: DiscoveryBlacklistScoreBehavior;
}

export interface DiscoveryKeywordImportResponse<T> {
  created_count: number;
  ignored_existing_count: number;
  ignored_empty_count: number;
  ignored_duplicate_count: number;
  records: T[];
}

export interface DiscoveryJob {
  id?: number;
  job_id: string;
  job_name: string;
  group_name: string | null;
  status: DiscoveryJobStatus;
  seed_count: number;
  candidate_count: number;
  seller_count: number;
  runtime_summary: DiscoveryRuntimeSummary;
  config_snapshot: Record<string, unknown>;
  config_overrides_snapshot: Record<string, unknown>;
  seed_keywords_snapshot: string[];
  error_message?: string | null;
  started_at?: string | null;
  paused_at?: string | null;
  finished_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DiscoveryJobCreatePayload {
  name?: string;
  config_overrides?: {
    limits?: {
      pages_per_seed?: number;
      max_candidates_per_seed?: number;
    };
  };
}

export interface DiscoveryJobCreateFormPayload {
  name: string;
  pages_per_seed?: number | null;
  max_candidates_per_seed?: number | null;
}

export interface DiscoveryAIEvidence {
  virtual: string;
  copyable: string;
}

export interface DiscoveryCandidateItem {
  id: number;
  job_id: string;
  group_name: string;
  record_status: DiscoveryRecordStatus;
  source_type: string;
  source_keyword?: string | null;
  source_seller_id?: string | null;
  item_id?: string | null;
  seller_id?: string | null;
  seller_nickname?: string | null;
  title: string;
  description?: string | null;
  price?: number | null;
  price_text?: string | null;
  wants_count?: number | null;
  view_count?: number | null;
  seller_feedback_count?: number | null;
  image_url?: string | null;
  item_url?: string | null;
  is_virtual?: boolean | null;
  is_copyable?: boolean | null;
  has_demand?: boolean | null;
  price_pass?: boolean | null;
  seller_is_specialist?: boolean | null;
  hard_filter_reason?: string | null;
  score_total?: number | null;
  score_breakdown: Record<string, number>;
  summary?: string | null;
  reason_payload: Record<string, unknown>;
  raw_payload: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DiscoveryCandidateUpdatePayload {
  group_name?: string;
  summary?: string | null;
}

export interface DiscoverySellerUpdatePayload {
  group_name?: string;
}

export interface DiscoveryPendingKeyword {
  id: number;
  job_id: string | null;
  keyword: string;
  normalized_keyword: string;
  group_name: string;
  enabled: boolean;
  record_status: DiscoveryRecordStatus;
  source_type: string;
  source_ref?: string | null;
  source_record_type?: string | null;
  source_record_id?: number | null;
  context_text?: string | null;
  notes?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DiscoveryPendingKeywordGroupResponse {
  groups: string[];
}

export interface DiscoveryPendingKeywordUpdatePayload {
  keyword?: string;
  group_name?: string;
  enabled?: boolean;
  notes?: string | null;
}

export interface DiscoveryPendingKeywordImportPayload {
  ids: number[];
  target_group?: string;
}

export interface DiscoveryPendingKeywordImportResponse {
  imported_count: number;
  skipped_count: number;
  errors: string[];
}

export interface DiscoveryPendingKeywordExtractionResponse {
  created_count: number;
  ignored_existing_count: number;
  ignored_empty_count: number;
  ignored_duplicate_count: number;
  records: DiscoveryPendingKeyword[];
}


export interface DiscoveryCandidateSeller {
  id: number;
  job_id: string;
  group_name: string;
  record_status: DiscoveryRecordStatus;
  seller_id: string;
  seller_nickname?: string | null;
  seller_url?: string | null;
  source_item_id?: string | null;
  candidate_item_count: number;
  virtual_item_count: number;
  feedback_count: number;
  average_candidate_score?: number | null;
  score_total?: number | null;
  score_breakdown: Record<string, number>;
  summary?: string | null;
  theme_summary?: string | null;
  raw_payload: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export type DiscoverySortOrder = 'asc' | 'desc'

export type DiscoveryCandidateSortBy =
  | 'created_at'
  | 'score_total'
  | 'price'
  | 'wants_count'
  | 'view_count'
  | 'seller_feedback_count'

export type DiscoverySellerSortBy =
  | 'created_at'
  | 'score_total'
  | 'average_candidate_score'
  | 'candidate_item_count'
  | 'virtual_item_count'
  | 'feedback_count'

export interface DiscoveryCandidateListParams {
  group_name?: string
  sort_by?: DiscoveryCandidateSortBy
  sort_order?: DiscoverySortOrder
}

export interface DiscoverySellerListParams {
  group_name?: string
  sort_by?: DiscoverySellerSortBy
  sort_order?: DiscoverySortOrder
}

export interface DiscoverySortOption<T extends string> {
  value: T
  label: string
}
