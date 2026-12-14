import type {
  AgentDecisionDetailOut,
  AgentDecisionRunRequest,
  AgentOverviewResponse,
  AgentRecommendationOut,
  ClusterOverviewResponse,
  ExecutionOverviewResponse,
  ExecutionPlanOut,
  ExecutionRollbackOut,
  ExecutionRunOut,
  ForecastingOverviewResponse,
  ForecastRunOut,
  ForecastRunRequest,
  ForecastSeriesOut,
  HealthResponse,
  InterferenceExperimentOut,
  InterferenceExperimentStartRequest,
  InterferenceOverviewResponse,
  ModuleStatusResponse,
  MonitoringOverviewResponse,
  OrchestrationCycleOut,
  OrchestrationExperimentOut,
  OrchestrationOverviewResponse,
  OrchestrationPolicyConfig,
  OptimizationOverviewResponse,
  OptimizationRunDetailOut,
  OptimizationRunRequest,
  PlatformSettingsPayload,
  ReadinessResponse,
  SchedulingExperimentOut,
  SchedulingExperimentRunPayload,
  SchedulingOverviewResponse,
  SchedulingPolicyConfig,
  SchedulingRequestOut,
  SchedulingRequestSubmitPayload,
  ServiceChainBlueprint,
  ServiceRegistryResponse,
  SystemStatusResponse,
  TimeWindow,
  WorkloadOverviewResponse,
  WorkloadRunOut,
  WorkloadStartRequest,
} from '@/types/api'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || '/api/v1'

export class ApiError extends Error {
  status: number
  code: string
  details?: unknown

  constructor(message: string, status: number, code = 'api_error', details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  })

  const text = await response.text()
  const payload = text ? JSON.parse(text) : null

  if (!response.ok) {
    const errObj = payload?.error
    throw new ApiError(
      errObj?.message || `Request failed with status ${response.status}`,
      response.status,
      errObj?.code || 'http_error',
      errObj?.details,
    )
  }

  return payload as T
}

export const apiClient = {
  getHealth: () => requestJson<HealthResponse>('/health'),
  getReadiness: () => requestJson<ReadinessResponse>('/health/ready'),
  getSystemStatus: () => requestJson<SystemStatusResponse>('/system/status'),
  getClusterOverview: () => requestJson<ClusterOverviewResponse>('/cluster/overview'),
  probeCluster: () =>
    requestJson<ClusterOverviewResponse>('/cluster/probe', { method: 'POST' }),
  getServiceRegistry: () => requestJson<ServiceRegistryResponse>('/services/registry'),
  getServiceChains: () => requestJson<ServiceChainBlueprint[]>('/services/chains'),
  getSettings: () => requestJson<PlatformSettingsPayload>('/settings'),
  updateSettings: (payload: PlatformSettingsPayload) =>
    requestJson<PlatformSettingsPayload>('/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  getModuleStatus: (modulePath: string) =>
    requestJson<ModuleStatusResponse>(`/${modulePath}/status`),
  getWorkloadOverview: () =>
    requestJson<WorkloadOverviewResponse>('/workloads/overview'),
  startWorkload: (payload: WorkloadStartRequest) =>
    requestJson<WorkloadRunOut>('/workloads/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stopWorkload: (runId: string) =>
    requestJson<WorkloadRunOut>(`/workloads/${runId}/stop`, {
      method: 'POST',
    }),
  getMonitoringOverview: (window: TimeWindow = '5m') =>
    requestJson<MonitoringOverviewResponse>(`/monitoring/overview?window=${window}`),
  collectMonitoringSnapshot: (window: TimeWindow = '5m') =>
    requestJson<MonitoringOverviewResponse>(`/monitoring/collect?window=${window}`, {
      method: 'POST',
    }),
  getInterferenceOverview: (window: TimeWindow = '5m') =>
    requestJson<InterferenceOverviewResponse>(`/interference/overview?window=${window}`),
  startInterferenceExperiment: (payload: InterferenceExperimentStartRequest) =>
    requestJson<InterferenceExperimentOut>('/interference/experiments/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stopInterferenceExperiment: (expId: string) =>
    requestJson<InterferenceExperimentOut>(`/interference/experiments/${expId}/stop`, {
      method: 'POST',
    }),
  getForecastingOverview: () =>
    requestJson<ForecastingOverviewResponse>('/forecasting/overview'),
  runForecasting: (payload: ForecastRunRequest) =>
    requestJson<ForecastRunOut[]>('/forecasting/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getForecastSeries: (requestClass: string, modelName?: string) =>
    requestJson<ForecastSeriesOut>(
      `/forecasting/series/${requestClass}${modelName ? `?model_name=${modelName}` : ''}`,
    ),
  getOptimizationOverview: () =>
    requestJson<OptimizationOverviewResponse>('/optimization/overview'),
  runOptimization: (payload: OptimizationRunRequest) =>
    requestJson<OptimizationRunDetailOut>('/optimization/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getOptimizationRun: (runId: string) =>
    requestJson<OptimizationRunDetailOut>(`/optimization/runs/${runId}`),
  getAgentOverview: () => requestJson<AgentOverviewResponse>('/agent/overview'),
  runAgentDecision: (payload: AgentDecisionRunRequest) =>
    requestJson<AgentDecisionDetailOut>('/agent/decisions/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  reviewAgentRecommendation: (
    recommendationId: string,
    action: 'approve' | 'reject',
    comment: string,
    bearerToken: string,
  ) =>
    requestJson<AgentRecommendationOut>(`/agent/recommendations/${recommendationId}/${action}`, {
      method: 'POST',
      headers: bearerToken.trim()
        ? { Authorization: `Bearer ${bearerToken.trim()}` }
        : undefined,
      body: JSON.stringify({ comment: comment || null }),
    }),
  getSchedulingOverview: () => requestJson<SchedulingOverviewResponse>('/scheduling/overview'),
  updateSchedulingPolicy: (payload: SchedulingPolicyConfig) =>
    requestJson<SchedulingPolicyConfig>('/scheduling/policies', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  submitScheduledRequest: (payload: SchedulingRequestSubmitPayload) =>
    requestJson<SchedulingRequestOut>('/scheduling/requests/submit', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runSchedulingExperiment: (payload: SchedulingExperimentRunPayload) =>
    requestJson<SchedulingExperimentOut>('/scheduling/experiments/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getExecutionOverview: () => requestJson<ExecutionOverviewResponse>('/execution/overview'),
  createExecutionPlan: (
    payload: {
      recommendation_id: string
      target_namespace: string
      target_deployment: string
      proposed_replicas?: number | null
    },
    bearerToken: string,
  ) =>
    requestJson<ExecutionPlanOut>('/execution/plans', {
      method: 'POST',
      headers: bearerToken.trim()
        ? { Authorization: `Bearer ${bearerToken.trim()}` }
        : undefined,
      body: JSON.stringify(payload),
    }),
  reviewExecutionPlan: (
    planId: string,
    action: 'approve' | 'reject',
    comment: string,
    bearerToken: string,
  ) =>
    requestJson<ExecutionPlanOut>(`/execution/plans/${planId}/${action}`, {
      method: 'POST',
      headers: bearerToken.trim()
        ? { Authorization: `Bearer ${bearerToken.trim()}` }
        : undefined,
      body: JSON.stringify({ comment: comment || null }),
    }),
  executeApprovedPlan: (planId: string, bearerToken: string, idempotencyKey?: string) =>
    requestJson<ExecutionRunOut>(`/execution/plans/${planId}/execute`, {
      method: 'POST',
      headers: bearerToken.trim()
        ? { Authorization: `Bearer ${bearerToken.trim()}` }
        : undefined,
      body: JSON.stringify({ idempotency_key: idempotencyKey || null }),
    }),
  proposeRollback: (runId: string, reason: string, bearerToken: string) =>
    requestJson<ExecutionRollbackOut>(`/execution/runs/${runId}/rollback`, {
      method: 'POST',
      headers: bearerToken.trim()
        ? { Authorization: `Bearer ${bearerToken.trim()}` }
        : undefined,
      body: JSON.stringify({ reason }),
    }),
  decideRollback: (
    rollbackId: string,
    action: 'approve' | 'reject',
    comment: string,
    bearerToken: string,
  ) =>
    requestJson<ExecutionRollbackOut>(`/execution/rollbacks/${rollbackId}/${action}`, {
      method: 'POST',
      headers: bearerToken.trim()
        ? { Authorization: `Bearer ${bearerToken.trim()}` }
        : undefined,
      body: JSON.stringify({ comment: comment || null }),
    }),
  getOrchestrationOverview: () =>
    requestJson<OrchestrationOverviewResponse>('/orchestration/overview'),
  updateOrchestrationPolicy: (payload: OrchestrationPolicyConfig, bearerToken: string) =>
    requestJson<OrchestrationPolicyConfig>('/orchestration/policies', {
      method: 'PUT',
      headers: bearerToken.trim()
        ? { Authorization: `Bearer ${bearerToken.trim()}` }
        : undefined,
      body: JSON.stringify(payload),
    }),
  runOrchestrationCycle: (payload: {
    scenario: string
    trigger_type: string
    target_deployment?: string
    bypass_cooldown?: boolean
  }) =>
    requestJson<OrchestrationCycleOut>('/orchestration/cycles/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runOrchestrationExperiment: (payload: {
    scenario: string
    request_count: number
    concurrency: number
    seed: number
    repeat_seeds: number
  }) =>
    requestJson<OrchestrationExperimentOut>('/orchestration/experiments/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}
