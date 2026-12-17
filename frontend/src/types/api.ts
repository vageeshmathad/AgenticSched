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

export type PhaseStatus =
  | 'completed'
  | 'in_progress'
  | 'pending'
  | 'blocked'
  | 'partially_verified'

export interface PhaseStatusItem {
  phase: number
  name: string
  status: PhaseStatus
  summary: string
  verification_note?: string | null
  runtime_note?: string | null
  module_path?: string | null
  module_label?: string | null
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

export interface InterferenceExperimentStartRequest {
  name: string
  target_node: string
  targets: string[]
  interferers: string[]
  repetitions: number
  concurrency: number
  measure_sec: number
  warmup_sec: number
  cooldown_sec: number
  intensity: number
  lambda_ewma: number
  seed: number
}

export interface InterferenceExperimentOut {
  id: string
  name: string
  status: 'running' | 'completed' | 'stopped' | 'failed'
  target_node: string
  targets: string[]
  interferers: string[]
  repetitions: number
  concurrency: number
  measure_sec: number
  intensity: number
  pairs_completed: number
  pairs_total: number
  error_message: string | null
  started_at: string
  ended_at: string | null
}

export interface PairMeasurementOut {
  id: number
  experiment_id: string
  target_service: string
  interferer: string
  node_name: string
  sample_count: number
  t_a_mean_ms: number
  t_a_median_ms: number
  t_a_p95_ms: number
  t_a_std_ms: number
  throughput_a_rps: number
  t_ab_mean_ms: number
  t_ab_median_ms: number
  t_ab_p95_ms: number
  t_ab_std_ms: number
  throughput_ab_rps: number
  s_ab: number
  s_ba: number | null
  cpu_a_cores: number | null
  cpu_ab_cores: number | null
  mem_a_mb: number | null
  mem_ab_mb: number | null
  throttled_ratio_ab: number | null
  failure_rate_a: number
  failure_rate_ab: number
  background_cpu_delta: number | null
  recorded_at: string
}

export interface MatrixCellOut {
  target_service: string
  interferer: string
  offline_s_ab: number | null
  online_s_ab: number | null
  effective_s_ab: number | null
  sample_count: number
  std_dev: number | null
  confidence: 'high' | 'medium' | 'low' | 'none'
  provenance: DataProvenance
  updated_at: string | null
}

export interface InterferenceMatrixResponse {
  rows: string[]
  cols: string[]
  cells: MatrixCellOut[]
  provenance: DataProvenance
}

export interface EwmaHistoryOut {
  id: number
  target_service: string
  interferer: string
  previous_estimate: number | null
  observed_s_ab: number
  new_estimate: number | null
  lambda_val: number
  accepted: boolean
  rejection_reason: string | null
  recorded_at: string
}

export interface ResourceSensitivityOut {
  service: string
  cpu_sensitivity: number
  memory_sensitivity: number
  io_sensitivity: number
  network_sensitivity: number
  provenance: DataProvenance
}

export interface NodeContentionOut {
  node: string
  services_placed: string[]
  cpu_utilization_pct: number | null
  memory_utilization_pct: number | null
  predicted_interference_score: number
  provenance: DataProvenance
}

export interface ServiceInterferenceEstimateOut {
  service: string
  node: string | null
  predicted_i: number
  observed_s_ab: number | null
  absolute_error: number | null
  provenance: DataProvenance
}

export interface ResourceAwareModelResponse {
  sensitivities: ResourceSensitivityOut[]
  node_contention: NodeContentionOut[]
  service_estimates: ServiceInterferenceEstimateOut[]
  mae: number | null
  rmse: number | null
  provenance: DataProvenance
}

export interface PerfResourceSampleOut {
  id: number
  service: string
  cpu_cores: number
  request_rate_rps: number
  throughput_rps: number
  mean_latency_ms: number
  p95_latency_ms: number
  error_rate: number
  source: string
  recorded_at: string
}

export interface PerfResourceFitOut {
  service: string
  sample_count: number
  samples: PerfResourceSampleOut[]
  alpha_f: number | null
  beta_f: number | null
  throughput_r2: number | null
  throughput_rmse: number | null
  gamma_f: number | null
  delay_r2: number | null
  delay_rmse: number | null
  suitable: boolean
  suitability_reason: string
  recommended_min_cpu_cores: number | null
  recommended_replicas: number | null
  target_rps_for_calc: number
  target_sla_ms_for_calc: number
  provenance: DataProvenance
}

export interface InterferenceOverviewResponse {
  provenance: DataProvenance
  matrix: InterferenceMatrixResponse
  experiments: InterferenceExperimentOut[]
  recent_measurements: PairMeasurementOut[]
  ewma_history: EwmaHistoryOut[]
  resource_model: ResourceAwareModelResponse
  perf_resource_fits: PerfResourceFitOut[]
  limitations: string[]
}

export type RequestClass = 'login' | 'browse' | 'cart' | 'checkout' | 'background'
export type ForecastSource = 'auto' | 'actual_monitoring' | 'synthetic_trace'
export type ForecastScenario = 'steady' | 'flash_sale' | 'gradual_drift' | 'high_checkout'
export type ForecastModelName = 'moving_average' | 'holt_winters' | 'gru' | 'lstm'

export interface ForecastRunRequest {
  request_classes?: RequestClass[]
  source: ForecastSource
  scenario: ForecastScenario
  horizon_steps: number
  step_seconds: number
  synthetic_points: number
  seed: number
  models: ForecastModelName[]
}

export interface ForecastEvaluationOut {
  run_id: string
  request_class: string
  model_name: string
  status: string
  rmse: number | null
  mae: number | null
  mape_percent: number | null
  mape_zero_skipped: number
  params: Record<string, unknown>
  reason: string | null
  evaluated_at: string
}

export interface ForecastPointOut {
  step_index: number
  timestamp: string
  split: string
  actual_rps: number | null
  predicted_rps: number | null
  lower_95: number | null
  upper_95: number | null
}

export interface ForecastRunOut {
  id: string
  request_class: string
  data_source: string
  scenario: string
  data_provenance: DataProvenance
  horizon_steps: number
  step_seconds: number
  seed: number
  total_points: number
  train_points: number
  val_points: number
  test_points: number
  missing_points_filled: number
  best_model: string | null
  status: string
  note: string | null
  created_at: string
  evaluations: ForecastEvaluationOut[]
}

export interface ForecastSeriesOut {
  run: ForecastRunOut
  model_name: string
  evaluation: ForecastEvaluationOut | null
  points: ForecastPointOut[]
}

export interface ForecastingOverviewResponse {
  status: string
  data_provenance: DataProvenance
  actual_monitoring_points_available: number
  freshness_age_sec: number | null
  latest_runs: ForecastRunOut[]
  evaluations: ForecastEvaluationOut[]
  history: ForecastRunOut[]
  notes: string[]
}

export type OptAlgorithm = 'nsga2' | 'milp' | 'greedy' | 'compare_all'
export type OptSource = 'auto' | 'actual_cluster' | 'synthetic_experiment'
export type OptScenario =
  | 'steady'
  | 'flash_sale'
  | 'noisy_neighbour'
  | 'high_priority_burst'
  | 'gradual_drift'

export interface NodeCapacityInput {
  name: string
  role: string
  ready: boolean
  schedulable: boolean
  cpu_capacity_cores: number
  memory_capacity_mb: number
  current_cpu_used_cores: number
  current_memory_used_mb: number
  provenance: DataProvenance
}

export interface OptimizationRunRequest {
  scenario: OptScenario
  source: OptSource
  algorithm: OptAlgorithm
  population_size: number
  generations: number
  seed: number
  repeat_seeds: number
  headroom_fraction: number
  migration_budget: number | null
  weights?: OptimizerWeights | null
}

export interface ObjectiveValuesOut {
  j_sla: number
  j_intf: number
  j_bal: number
  j_cost: number
  j_mig: number
}

export interface NodeAllocationOut {
  node: string
  ready: boolean
  schedulable: boolean
  cpu_capacity_cores: number
  memory_capacity_mb: number
  cpu_allocated_cores: number
  memory_allocated_mb: number
  cpu_utilization_pct: number
  memory_utilization_pct: number
  remaining_cpu_cores: number
  remaining_memory_mb: number
  services: Record<string, number>
}

export interface ServiceAllocationOut {
  service: string
  current_replicas: number
  recommended_replicas: number
  replica_delta: number
  predicted_rps: number
  node_distribution: Record<string, number>
  utilization_ratio: number
  predicted_latency_ms: number
}

export interface OptimizationSolutionOut {
  solution_key: string
  source_algorithm: string
  is_selected: boolean
  is_pareto: boolean
  feasible: boolean
  constraint_violations: string[]
  objectives: ObjectiveValuesOut
  weighted_compromise_score: number | null
  checkout_latency_ms: number
  sla_violation_rate: number
  chain_latencies_ms: Record<string, number>
  total_replicas: number
  total_migrations: number
  interference_coverage_pct: number
  unmeasured_pairs_count: number
  node_allocations: NodeAllocationOut[]
  service_allocations: ServiceAllocationOut[]
  selection_rationale: string | null
}

export interface BaselineComparisonItem {
  algorithm: string
  feasible_rate: number
  runs_count: number
  runtime_ms_mean: number
  runtime_ms_std: number
  j_sla_mean: number
  j_sla_std: number
  j_intf_mean: number
  j_bal_mean: number
  j_cost_mean: number
  j_mig_mean: number
  checkout_latency_ms_mean: number
  sla_violation_rate_mean: number
  total_replicas_mean: number
  total_migrations_mean: number
  notes: string | null
}

export interface OptimizationReadinessOut {
  ready: boolean
  kubernetes_reachable: boolean
  prometheus_reachable: boolean
  worker_nodes_available: number
  services_count: number
  interference_measured_cells: number
  interference_total_cells: number
  forecast_classes_ready: number
  perf_resource_suitable_count: number
  pymoo_available: boolean
  scipy_milp_available: boolean
  ortools_available: boolean
  ortools_note: string
  data_provenance: DataProvenance
  warnings: string[]
}

export interface OptimizationRunDetailOut {
  id: string
  scenario: string
  algorithm: string
  data_source: string
  data_provenance: DataProvenance
  status: string
  feasible: boolean
  seed: number
  population_size: number
  generations: number
  runtime_ms: number
  pareto_count: number
  weights_used: OptimizerWeights
  headroom_fraction: number
  migration_budget: number | null
  demand_rps: Record<string, number>
  selected_recommendation: OptimizationSolutionOut | null
  pareto_solutions: OptimizationSolutionOut[]
  baseline_comparisons: BaselineComparisonItem[]
  infeasibility_reasons: string[]
  warnings: string[]
  assumptions: string[]
  proposal_only: boolean
  created_at: string
}

export interface OptimizationOverviewResponse {
  readiness: OptimizationReadinessOut
  latest_run: OptimizationRunDetailOut | null
  history: OptimizationRunDetailOut[]
  nodes_preview: NodeCapacityInput[]
  meta: Record<string, unknown>
}

export type ConfidenceLevel =
  | 'high_evidence'
  | 'moderate_evidence'
  | 'low_evidence'
  | 'insufficient_evidence'

export type RecommendationStatus =
  | 'draft'
  | 'awaiting_review'
  | 'approved'
  | 'rejected'
  | 'expired'
  | 'superseded'

export interface ObservationItemOut {
  category: string
  metric_key: string
  value: unknown
  unit: string | null
  source: string
  provenance: DataProvenance
  freshness_sec: number | null
  available: boolean
  observed_at: string
}

export interface WorkflowStepOut {
  step: string
  status: 'completed' | 'skipped' | 'failed'
  detail: string
}

export interface SituationAssessmentOut {
  situation_type: string
  severity: 'info' | 'warning' | 'critical'
  confidence_level: ConfidenceLevel
  affected_services: string[]
  relevant_classes: string[]
  detected_risks: string[]
  evidence_reasons: string[]
  data_provenance: DataProvenance
  freshness_sec: number | null
  observations: ObservationItemOut[]
}

export interface ToolCallOut {
  step_order: number
  tool_name: string
  input_payload: Record<string, unknown>
  output_payload: Record<string, unknown>
  status: 'ok' | 'error' | 'rejected'
  duration_ms: number
  error_message: string | null
  called_at: string
}

export interface ValidationCheckOut {
  check_name: string
  passed: boolean
  detail: string
}

export interface ReviewRecordOut {
  id: number
  recommendation_id: string
  action: 'approved' | 'rejected'
  reviewer_id: string
  reviewer_role: string
  comment: string | null
  reviewed_at: string
}

export interface AgentRecommendationOut {
  id: string
  decision_id: string
  status: RecommendationStatus
  action_type: string
  optimization_run_id: string | null
  solution_key: string | null
  feasible: boolean
  validation_passed: boolean
  confidence_level: ConfidenceLevel
  checkout_latency_ms: number | null
  sla_violation_rate: number | null
  total_replicas: number | null
  total_migrations: number | null
  expected_delta: {
    replica_scale_delta?: number
    proposed_node_reassignments?: number
    executed_k8s_migrations?: number
    service_changes?: Array<{
      service: string
      current_replicas: number
      recommended_replicas: number
      delta: number
      node_distribution: Record<string, number>
    }>
    chain_latencies_ms?: Record<string, number>
  }
  validation_results: ValidationCheckOut[]
  uncertainty_notes: string[]
  rationale: string
  proposal_only: boolean
  expires_at: string
  created_at: string
  reviews: ReviewRecordOut[]
}

export interface AgentDecisionDetailOut {
  id: string
  idempotency_key: string | null
  trigger: string
  scenario: string
  decision_mode: 'deterministic_fallback' | 'llm_assisted' | 'human_override'
  llm_provider: string
  llm_model: string | null
  status: string
  situation_type: string
  severity: 'info' | 'warning' | 'critical'
  confidence_level: ConfidenceLevel
  affected_services: string[]
  relevant_classes: string[]
  workflow_steps: WorkflowStepOut[]
  candidate_comparisons: Array<Record<string, unknown>>
  warnings: string[]
  summary: string
  explanation: string
  started_at: string
  completed_at: string | null
  observations: ObservationItemOut[]
  tool_calls: ToolCallOut[]
  recommendation: AgentRecommendationOut | null
  duplicate_reused: boolean
}

export interface AgentPolicyOut {
  scenario: string
  cpu_high_pct: number
  mem_high_pct: number
  latency_sla_ratio: number
  intf_high_threshold: number
  max_migrations: number
  recommendation_ttl_sec: number
  protect_checkout: boolean
  policy_summary: string
  updated_at: string
}

export interface AgentActivityItemOut {
  timestamp: string
  event_type: string
  decision_id: string
  status: string
  detail: string
}

export interface AgentStatusSummaryOut {
  status: 'active' | 'disabled'
  agent_mode: 'disabled' | 'approval_required' | 'autonomous'
  decision_mode: 'deterministic_fallback' | 'llm_assisted'
  llm_provider: string
  llm_key_configured: boolean
  llm_operational: boolean
  fallback_active: boolean
  autonomous_execution_enabled: boolean
  latest_decision_id: string | null
  latest_situation: string | null
  pending_recommendations_count: number
  latest_confidence: ConfidenceLevel | null
  message: string
}

export interface AgentOverviewResponse {
  supervisor: AgentStatusSummaryOut
  current_assessment: SituationAssessmentOut
  latest_decision: AgentDecisionDetailOut | null
  recommendations: AgentRecommendationOut[]
  decision_history: AgentDecisionDetailOut[]
  policies: AgentPolicyOut[]
  activity_timeline: AgentActivityItemOut[]
}

export interface AgentDecisionRunRequest {
  scenario: OptScenario
  trigger?: 'manual_operator' | 'scheduled_check' | 'workload_alert'
  source: OptSource
  seed: number
  idempotency_key?: string | null
}

export type SchedulingPolicyLiteral =
  | 'fifo'
  | 'strict_priority'
  | 'weighted_fair_queuing'
  | 'earliest_deadline_first'
  | 'adaptive_priority'

export type RequestClassLiteral =
  | 'checkout'
  | 'cart'
  | 'login'
  | 'search'
  | 'browse'
  | 'background'

export interface SchedulingPolicyConfig {
  active_policy: SchedulingPolicyLiteral
  max_queue_capacity: number
  overload_threshold_ratio: number
  max_wait_ms: number
  max_retries: number
  starvation_threshold_ms: number
  aging_boost_per_sec: number
  protect_checkout: boolean
  background_defer_on_overload: boolean
  wfq_weights: Record<string, number>
}

export interface TraceSpanOut {
  stage: string
  service: string
  parallel_group: string | null
  duration_ms: number
  status: string
}

export interface SchedulingRequestOut {
  id: string
  idempotency_key: string | null
  route_path: string
  request_class: RequestClassLiteral
  chain_id: string
  policy_used: SchedulingPolicyLiteral
  priority: number
  spoofing_detected: boolean
  queue_name: string
  retry_count: number
  estimated_cpu_cost: number
  status: string
  rejection_reason: string | null
  queue_wait_ms: number
  service_exec_ms: floatNumberOrNumber
  end_to_end_ms: number
  target_sla_ms: number
  sla_met: boolean
  provenance: DataProvenance
  trace: TraceSpanOut[]
  arrived_at: string
  deadline_at: string
  completed_at: string | null
  duplicate_reused: boolean
}

type floatNumberOrNumber = number

export interface SchedulingDecisionOut {
  id: number
  request_id: string
  request_class: string
  policy: string
  decision: string
  score: number
  queue_depth_at_decision: number
  reason: string
  decided_at: string
}

export interface QueueOverviewOut {
  queue_backend: string
  redis_connected: boolean
  total_depth: number
  max_capacity: number
  overload_active: boolean
  per_class_depth: Record<string, number>
  queued_items: Array<Record<string, unknown>>
}

export interface RequestClassMetricOut {
  request_class: string
  priority: number
  submitted: intOrNumber
  completed: number
  rejected: number
  deferred: number
  expired: number
  throughput_rps: number
  mean_wait_ms: number
  mean_latency_ms: number
  p95_latency_ms: number
  failure_rate: number
}

type intOrNumber = number

export interface SchedulingMetricOut {
  experiment_id: string
  scenario: string
  policy: string
  mean_latency_ms: number
  p95_latency_ms: number
  p99_latency_ms: number
  mean_queue_wait_ms: number
  throughput_rps: number
  failure_rate: number
  timeout_rate: number
  admission_rejection_rate: number
  checkout_success_rate: number
  checkout_sla_violation_rate: number
  priority_satisfaction: number
  background_completion_rate: number
  starvation_incidents: number
  jains_fairness_index: number
  scheduling_overhead_ms: number
  per_class: Record<string, Record<string, number>>
  std_summary: Record<string, number>
}

export interface SchedulingExperimentOut {
  id: string
  scenario: string
  policy: string
  seed: number
  repeat_seeds: number
  request_count: number
  concurrency: number
  provenance: DataProvenance
  status: string
  created_at: string
  metrics: SchedulingMetricOut[]
}

export interface SchedulingOverviewResponse {
  status: string
  active_policy: SchedulingPolicyConfig
  queue: QueueOverviewOut
  provenance: DataProvenance
  total_requests_processed: number
  mean_queue_wait_ms: number
  p95_latency_ms: number
  admission_rejection_rate: number
  checkout_sla_compliance_rate: number
  per_class_metrics: RequestClassMetricOut[]
  recent_requests: SchedulingRequestOut[]
  recent_decisions: SchedulingDecisionOut[]
  experiments: SchedulingExperimentOut[]
  latest_comparison: SchedulingMetricOut[]
  notes: string[]
}

export interface SchedulingRequestSubmitPayload {
  route_path: string
  idempotency_key?: string | null
  deadline_ms?: number | null
  retry_count?: number
  claimed_priority?: number | null
  claimed_class?: string | null
  execution_mode?: 'simulated_chain' | 'live_gateway'
}

export interface SchedulingExperimentRunPayload {
  scenario: OptScenario
  policies?: SchedulingPolicyLiteral[]
  request_count: number
  concurrency: number
  seed: number
  repeat_seeds: number
  execution_mode?: 'simulated_chain' | 'live_gateway'
}

export interface ExecutionPolicyConfig {
  allowed_namespaces: string[]
  allowed_deployments: string[]
  min_replicas: number
  max_replicas: number
  max_replica_increase_per_op: number
  max_replica_decrease_per_op: number
  protected_min_checkout_replicas: number
  max_concurrent_executions: number
  execution_timeout_sec: number
  rollout_timeout_sec: number
  cooldown_sec: number
  headroom_fraction: number
  rollback_latency_threshold_ms: number
  plan_ttl_sec: number
}

export interface ExecutionValidationOut {
  check_name: string
  passed: boolean
  detail: string
  checked_at: string
}

export interface ExecutionApprovalOut {
  id: number
  plan_id: string
  plan_hash_at_decision: string
  action: 'approved' | 'rejected'
  actor_id: string
  actor_role: string
  comment: string | null
  decided_at: string
}

export interface ExecutionPlanOut {
  id: string
  source_recommendation_id: string
  source_optimization_run_id: string | null
  target_namespace: string
  target_deployment: string
  operation: string
  current_replicas: number
  proposed_replicas: number
  current_revision: string
  resource_version: string | null
  expected_resource_impact: Record<string, unknown>
  reason: string
  supporting_evidence: Record<string, unknown>
  sla_implications: string
  risk_classification: string
  rollback_strategy: string
  plan_hash: string
  status: string
  validation_passed: boolean
  validations: ExecutionValidationOut[]
  approvals: ExecutionApprovalOut[]
  expires_at: string
  created_at: string
  updated_at: string
}

export interface ExecutionStepOut {
  step_order: number
  step_name: string
  status: string
  detail: string
  recorded_at: string
}

export interface ExecutionRunOut {
  id: string
  plan_id: string
  idempotency_key: string
  actor_id: string
  actor_role: string
  status: string
  pre_metrics: Record<string, unknown>
  post_metrics: Record<string, unknown>
  k8s_response: Record<string, unknown>
  error_message: string | null
  steps: ExecutionStepOut[]
  started_at: string
  completed_at: string | null
}

export interface ExecutionRollbackOut {
  id: string
  plan_id: string
  run_id: string
  target_namespace: string
  target_deployment: string
  previous_replicas: number
  previous_revision: string
  current_replicas: number
  reason: string
  status: string
  proposed_by: string
  approved_by: string | null
  detail: string
  created_at: string
  executed_at: string | null
}

export interface ExecutionAuditOut {
  id: number
  plan_id: string | null
  run_id: string | null
  actor_id: string
  actor_role: string
  action: string
  target: string
  detail: string
  outcome: string
  created_at: string
}

export interface ExecutionReadinessOut {
  kubernetes_reachable: boolean
  controller_status: string
  provenance: DataProvenance
  pending_approvals: number
  active_executions: number
  succeeded_executions: number
  failed_executions: number
  rolled_back_executions: number
  policy: ExecutionPolicyConfig
  notes: string[]
}

export interface ExecutionOverviewResponse {
  readiness: ExecutionReadinessOut
  plans: ExecutionPlanOut[]
  runs: ExecutionRunOut[]
  rollbacks: ExecutionRollbackOut[]
  audits: ExecutionAuditOut[]
}

export type ControlModeLiteral = 'observe_only' | 'recommendation_only' | 'human_approved_execution'

export interface OrchestrationPolicyConfig {
  control_mode: ControlModeLiteral
  periodic_interval_sec: number
  cooldown_sec: number
  min_observation_sec: number
  hysteresis_cpu_delta_pct: number
  hysteresis_latency_delta_ms: number
  min_improvement_ratio: number
  max_actions_per_hour: number
  rollback_cooldown_sec: number
  max_concurrent_cycles: number
}

export interface OrchestrationStageOut {
  stage_order: number
  stage_name: string
  status: string
  evidence_ref: string | null
  detail: string
  timestamp: string
}

export interface OrchestrationCycleOut {
  id: string
  idempotency_key: string | null
  trigger_type: string
  scenario: string
  control_mode: ControlModeLiteral
  status: string
  current_stage: string
  stages: OrchestrationStageOut[]
  pre_metrics: Record<string, unknown>
  post_metrics: Record<string, unknown>
  outcome_comparison: Record<string, unknown>
  warnings: string[]
  workload_confounder_detected: boolean
  decision_id: string | null
  recommendation_id: string | null
  execution_plan_id: string | null
  execution_run_id: string | null
  summary: string
  started_at: string
  completed_at: string | null
}

export interface OrchestrationBenchmarkMetricOut {
  experiment_id: string
  scenario: string
  strategy: string
  sample_count: number
  checkout_success_mean: number
  checkout_success_std: number
  p95_latency_mean_ms: number
  p95_latency_std_ms: number
  p99_latency_mean_ms: number
  sla_violation_rate_mean: number
  throughput_rps_mean: number
  jains_fairness_mean: number
  starvation_incidents_mean: number
  resource_efficiency_score: number
  interference_score: number
  scaling_actions_count: number
  execution_overhead_ms: number
  stability_score: number
  rollback_count: number
  submitted_count_mean?: number
  completed_count_mean?: number
  dropped_count_mean?: number
  expired_count_mean?: number
  failed_count_mean?: number
  completion_rate_mean?: number
  oscillation_events_count?: number
}

export interface OrchestrationExperimentOut {
  id: string
  scenario: string
  seed: number
  repeat_seeds: number
  request_count: number
  concurrency: number
  provenance: DataProvenance
  status: string
  created_at: string
  metrics: OrchestrationBenchmarkMetricOut[]
}

export interface OrchestrationOverviewResponse {
  status: string
  policy: OrchestrationPolicyConfig
  provenance: DataProvenance
  active_cycles: number
  completed_cycles: number
  interrupted_recovered: intOrNumber
  latest_cycle: OrchestrationCycleOut | null
  cycles: OrchestrationCycleOut[]
  experiments: OrchestrationExperimentOut[]
  latest_comparison: OrchestrationBenchmarkMetricOut[]
  notes: string[]
}
