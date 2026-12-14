export type DataProvenance = 'actual' | 'simulated' | 'synthetic' | 'blueprint' | 'unavailable'

export interface HealthResponse {
  status: 'ok' | 'degraded'
  service: string
  version: string
  environment: string
  timestamp: string
  uptime_seconds: number
  provenance: DataProvenance
}

export interface ReadinessCheck {
  name: string
  ready: boolean
  detail: string
}

export interface ReadinessResponse {
  status: 'ready' | 'degraded'
  timestamp: string
  checks: ReadinessCheck[]
  provenance: DataProvenance
}

export interface HostRuntimeMetrics {
  cpu_percent: number
  memory_percent: number
  memory_used_mb: number
  memory_total_mb: number
  cpu_count_logical: number
  provenance: DataProvenance
}

export interface PhaseStatusItem {
  phase: number
  name: string
  status: 'completed' | 'in_progress' | 'pending'
  summary: string
}

export interface AuditEventOut {
  id: number
  event_type: string
  source: string
  severity: string
  message: string
  created_at: string
}

export interface SystemStatusResponse {
  app_name: string
  version: string
  environment: string
  current_phase: number
  uptime_seconds: number
  database_connected: boolean
  kubernetes_reachable: boolean
  prometheus_reachable: boolean
  llm_provider: string
  llm_key_configured: boolean
  host_metrics: HostRuntimeMetrics
  phases: PhaseStatusItem[]
  recent_events: AuditEventOut[]
  provenance: DataProvenance
}

export interface ClusterNodeOut {
  name: string
  role: string
  ready: boolean
  kubelet_version: string
  os_image: string
  cpu_capacity: string
  memory_capacity: string
}

export interface ClusterPodOut {
  name: string
  namespace: string
  node_name: string | null
  phase: string
  ready: boolean
}

export interface ClusterOverviewResponse {
  reachable: boolean
  context: string
  namespace: string
  cluster_status: 'connected' | 'unreachable'
  message: string
  node_count: number
  pod_count: number
  nodes: ClusterNodeOut[]
  pods: ClusterPodOut[]
  checked_at: string
  provenance: DataProvenance
}

export interface MicroserviceBlueprint {
  id: string
  name: string
  tier: 'gateway' | 'core' | 'critical' | 'background'
  criticality: 'critical' | 'high' | 'normal' | 'deferrable'
  chains: string[]
  deployed: boolean
  target_phase: number
  description: string
}

export interface ServiceChainStep {
  from_service: string
  to_service: string
  parallel_group: string | null
}

export interface ServiceChainBlueprint {
  id: string
  name: string
  priority_class: 'critical' | 'high' | 'normal' | 'low'
  target_sla_ms: number | null
  services: string[]
  edges: ServiceChainStep[]
  notes: string
}

export interface ServiceRegistryResponse {
  deployed_count: number
  blueprint_count: number
  services: MicroserviceBlueprint[]
  chains: ServiceChainBlueprint[]
  provenance: DataProvenance
  note: string
}

export interface OptimizerWeights {
  sla: number
  interference: number
  balance: number
  cost: number
  migration: number
}

export interface PlatformSettingsPayload {
  monitoring_interval_sec: number
  agent_mode: 'disabled' | 'approval_required' | 'autonomous'
  llm_provider: 'rule_fallback' | 'openai' | 'gemini' | 'anthropic' | 'ollama'
  checkout_sla_ms: number
  max_background_deferral_sec: number
  rescheduling_cooldown_sec: number
  migration_budget_per_cycle: number
  theme_preference: 'dark' | 'light'
  optimizer_weights: OptimizerWeights
}

export interface ModuleStatusResponse {
  module: string
  title: string
  target_phase: number
  status: 'active' | 'pending_phase'
  data_provenance: DataProvenance
  message: string
  planned_capabilities: string[]
  items: Record<string, unknown>[]
}

export type ScenarioName =
  | 'steady'
  | 'flash_sale'
  | 'noisy_neighbour'
  | 'high_priority_burst'
  | 'gradual_drift'

export type BackgroundJobType =
  | 'cpu_intensive'
  | 'memory_intensive'
  | 'io_intensive'
  | 'network_intensive'

export interface WorkloadScenarioInfo {
  name: ScenarioName
  title: string
  description: string
  task_weights: Record<string, number>
  default_background_jobs: BackgroundJobType[]
}

export interface WorkloadStartRequest {
  scenario: ScenarioName
  concurrent_users: number
  spawn_rate: number
  duration_sec: number
  seed: number
  background_jobs: BackgroundJobType[]
  background_intensity: number
  target_url: string
}

export interface WorkloadClassMetric {
  requests: number
  failures: number
  avg_latency_ms: number
  p95_latency_ms: number
  rps: number
}

export interface WorkloadRunOut {
  id: string
  scenario: ScenarioName
  status: 'running' | 'completed' | 'stopped' | 'failed'
  target_url: string
  concurrent_users: number
  spawn_rate: number
  duration_sec: number
  seed: number
  background_jobs: BackgroundJobType[]
  background_intensity: number
  active_users: number
  request_count: number
  error_count: number
  failure_rate: number
  throughput_rps: number
  avg_latency_ms: number
  p95_latency_ms: number
  per_class: Record<string, WorkloadClassMetric>
  error_message: string | null
  started_at: string
  ended_at: string | null
  provenance: DataProvenance
}

export interface WorkloadOverviewResponse {
  active_run: WorkloadRunOut | null
  history: WorkloadRunOut[]
  scenarios: WorkloadScenarioInfo[]
  limits: {
    max_concurrent_users: number
    max_spawn_rate: number
    max_duration_sec: number
  }
  provenance: DataProvenance
}

export type TimeWindow = '1m' | '5m' | '15m' | '1h'

export interface MonitoringTargetOut {
  job: string
  instance: string
  health: 'up' | 'down' | 'unknown'
  last_scrape: string | null
  last_error: string | null
  scrape_interval: string | null
}

export interface MonitoringFreshnessOut {
  prometheus_reachable: boolean
  prometheus_url: string
  targets_up: number
  targets_down: number
  targets_total: number
  latest_scrape_age_sec: number | null
  fresh: boolean
  collected_at: string
  warnings: string[]
}

export interface NodeMetricOut {
  node: string
  role: string
  ready: boolean
  cpu_percent: number | null
  memory_percent: number | null
  memory_used_mb: number | null
  memory_total_mb: number | null
  network_rx_bps: number | null
  network_tx_bps: number | null
  disk_read_bps: number | null
  disk_write_bps: number | null
}

export interface PodMetricOut {
  pod: string
  service: string
  node: string | null
  phase: string
  ready: boolean
  restarts: number
  cpu_cores: number | null
  memory_mb: number | null
  network_rx_bps: number | null
  network_tx_bps: number | null
  fs_read_bps: number | null
  fs_write_bps: number | null
}

export interface ServiceMetricOut {
  service: string
  desired_replicas: number
  ready_replicas: number
  request_count: number | null
  rps: number | null
  mean_latency_ms: number | null
  p95_latency_ms: number | null
  error_count: number | null
  error_rate: number | null
  in_flight: number | null
}

export interface ServiceChainMetricOut {
  chain: string
  priority_class: string
  sla_target_ms: number | null
  request_count: number | null
  rps: number | null
  mean_latency_ms: number | null
  p95_latency_ms: number | null
  sla_breached: boolean
}

export interface ServiceEdgeTrafficOut {
  source_service: string
  target_service: string
  request_count: number
  rps: number | null
  error_count: number
}

export interface RequestSummaryOut {
  window: TimeWindow
  total_requests: number | null
  throughput_rps: number | null
  mean_latency_ms: number | null
  p95_latency_ms: number | null
  error_count: number | null
  error_rate: number | null
  provenance: DataProvenance
}

export interface HistoricalPointOut {
  timestamp: string
  cpu_percent: number | null
  memory_percent: number | null
  rps: number | null
  mean_latency_ms: number | null
  p95_latency_ms: number | null
  error_rate: number | null
}

export interface MonitoringAlertOut {
  severity: 'critical' | 'warning' | 'info'
  source: string
  title: string
  detail: string
}

export interface MonitoringOverviewResponse {
  window: TimeWindow
  provenance: DataProvenance
  freshness: MonitoringFreshnessOut
  cluster_summary: RequestSummaryOut
  cluster_cpu_percent: number | null
  cluster_memory_percent: number | null
  cluster_network_rx_bps: number | null
  cluster_network_tx_bps: number | null
  nodes: NodeMetricOut[]
  pods: PodMetricOut[]
  services: ServiceMetricOut[]
  chains: ServiceChainMetricOut[]
  service_edges: ServiceEdgeTrafficOut[]
  targets: MonitoringTargetOut[]
  history: HistoricalPointOut[]
  alerts: MonitoringAlertOut[]
  limitations: string[]
}
