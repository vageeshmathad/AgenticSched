import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '@/api/client'
import type {
  AgentDecisionRunRequest,
  ForecastRunRequest,
  InterferenceExperimentStartRequest,
  OptimizationRunRequest,
  OrchestrationPolicyConfig,
  PlatformSettingsPayload,
  SchedulingExperimentRunPayload,
  SchedulingPolicyConfig,
  SchedulingRequestSubmitPayload,
  TimeWindow,
  WorkloadStartRequest,
} from '@/types/api'

export const queryKeys = {
  health: ['health'] as const,
  readiness: ['readiness'] as const,
  systemStatus: ['systemStatus'] as const,
  cluster: ['cluster'] as const,
  services: ['services'] as const,
  chains: ['chains'] as const,
  settings: ['settings'] as const,
  workloads: ['workloads'] as const,
  monitoring: (window: TimeWindow) => ['monitoring', window] as const,
  interference: (window: TimeWindow) => ['interference', window] as const,
  forecasting: ['forecasting'] as const,
  forecastSeries: (reqClass: string, model: string) =>
    ['forecastSeries', reqClass, model] as const,
  optimization: ['optimization'] as const,
  agent: ['agent'] as const,
  scheduling: ['scheduling'] as const,
  execution: ['execution'] as const,
  orchestration: ['orchestration'] as const,
  module: (name: string) => ['module', name] as const,
}

export function useHealthQuery() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: apiClient.getHealth,
    refetchInterval: 15_000,
  })
}

export function useSystemStatusQuery() {
  return useQuery({
    queryKey: queryKeys.systemStatus,
    queryFn: apiClient.getSystemStatus,
    refetchInterval: 10_000,
  })
}

export function useClusterOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.cluster,
    queryFn: apiClient.getClusterOverview,
  })
}

export function useClusterProbeMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: apiClient.probeCluster,
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.cluster, data)
      void qc.invalidateQueries({ queryKey: queryKeys.systemStatus })
    },
  })
}

export function useServiceRegistryQuery() {
  return useQuery({
    queryKey: queryKeys.services,
    queryFn: apiClient.getServiceRegistry,
  })
}

export function useSettingsQuery() {
  return useQuery({
    queryKey: queryKeys.settings,
    queryFn: apiClient.getSettings,
  })
}

export function useUpdateSettingsMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: PlatformSettingsPayload) => apiClient.updateSettings(payload),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.settings, updated)
      void qc.invalidateQueries({ queryKey: queryKeys.systemStatus })
    },
  })
}

export function useModuleStatusQuery(moduleName: string) {
  return useQuery({
    queryKey: queryKeys.module(moduleName),
    queryFn: () => apiClient.getModuleStatus(moduleName),
  })
}

export function useWorkloadOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.workloads,
    queryFn: apiClient.getWorkloadOverview,
    refetchInterval: (query) => (query.state.data?.active_run ? 1_500 : 8_000),
  })
}

export function useStartWorkloadMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: WorkloadStartRequest) => apiClient.startWorkload(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.workloads })
      void qc.invalidateQueries({ queryKey: queryKeys.systemStatus })
    },
  })
}

export function useStopWorkloadMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (runId: string) => apiClient.stopWorkload(runId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.workloads })
      void qc.invalidateQueries({ queryKey: queryKeys.systemStatus })
    },
  })
}

export function useMonitoringOverviewQuery(window: TimeWindow, autoRefresh: boolean) {
  return useQuery({
    queryKey: queryKeys.monitoring(window),
    queryFn: () => apiClient.getMonitoringOverview(window),
    refetchInterval: autoRefresh ? 10_000 : false,
  })
}

export function useCollectMonitoringMutation(window: TimeWindow) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiClient.collectMonitoringSnapshot(window),
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.monitoring(window), data)
    },
  })
}

export function useInterferenceOverviewQuery(window: TimeWindow) {
  return useQuery({
    queryKey: queryKeys.interference(window),
    queryFn: () => apiClient.getInterferenceOverview(window),
    refetchInterval: (query) =>
      query.state.data?.experiments.some((e) => e.status === 'running') ? 2_500 : 12_000,
  })
}

export function useStartInterferenceMutation(window: TimeWindow) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: InterferenceExperimentStartRequest) =>
      apiClient.startInterferenceExperiment(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.interference(window) })
    },
  })
}

export function useStopInterferenceMutation(window: TimeWindow) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (expId: string) => apiClient.stopInterferenceExperiment(expId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.interference(window) })
    },
  })
}

export function useForecastingOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.forecasting,
    queryFn: apiClient.getForecastingOverview,
    refetchInterval: 15_000,
  })
}

export function useForecastSeriesQuery(requestClass: string, modelName: string, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.forecastSeries(requestClass, modelName),
    queryFn: () => apiClient.getForecastSeries(requestClass, modelName),
    enabled,
    retry: false,
  })
}

export function useRunForecastingMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: ForecastRunRequest) => apiClient.runForecasting(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.forecasting })
      void qc.invalidateQueries({ queryKey: ['forecastSeries'] })
    },
  })
}

export function useOptimizationOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.optimization,
    queryFn: apiClient.getOptimizationOverview,
    refetchInterval: 20_000,
  })
}

export function useRunOptimizationMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: OptimizationRunRequest) => apiClient.runOptimization(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.optimization })
    },
  })
}

export function useAgentOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.agent,
    queryFn: apiClient.getAgentOverview,
    refetchInterval: 15_000,
  })
}

export function useRunAgentDecisionMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: AgentDecisionRunRequest) => apiClient.runAgentDecision(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.agent })
      void qc.invalidateQueries({ queryKey: queryKeys.optimization })
    },
  })
}

export function useReviewRecommendationMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      recommendationId,
      action,
      comment,
      bearerToken,
    }: {
      recommendationId: string
      action: 'approve' | 'reject'
      comment: string
      bearerToken: string
    }) => apiClient.reviewAgentRecommendation(recommendationId, action, comment, bearerToken),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.agent })
    },
  })
}

export function useSchedulingOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.scheduling,
    queryFn: apiClient.getSchedulingOverview,
    refetchInterval: 10_000,
  })
}

export function useUpdateSchedulingPolicyMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: SchedulingPolicyConfig) => apiClient.updateSchedulingPolicy(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.scheduling })
    },
  })
}

export function useSubmitScheduledRequestMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: SchedulingRequestSubmitPayload) =>
      apiClient.submitScheduledRequest(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.scheduling })
    },
  })
}

export function useRunSchedulingExperimentMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: SchedulingExperimentRunPayload) =>
      apiClient.runSchedulingExperiment(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.scheduling })
    },
  })
}

export function useExecutionOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.execution,
    queryFn: apiClient.getExecutionOverview,
    refetchInterval: 10_000,
  })
}

export function useCreateExecutionPlanMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      payload,
      bearerToken,
    }: {
      payload: {
        recommendation_id: string
        target_namespace: string
        target_deployment: string
        proposed_replicas?: number | null
      }
      bearerToken: string
    }) => apiClient.createExecutionPlan(payload, bearerToken),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.execution })
    },
  })
}

export function useReviewExecutionPlanMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      planId,
      action,
      comment,
      bearerToken,
    }: {
      planId: string
      action: 'approve' | 'reject'
      comment: string
      bearerToken: string
    }) => apiClient.reviewExecutionPlan(planId, action, comment, bearerToken),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.execution })
    },
  })
}

export function useExecuteApprovedPlanMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      planId,
      bearerToken,
      idempotencyKey,
    }: {
      planId: string
      bearerToken: string
      idempotencyKey?: string
    }) => apiClient.executeApprovedPlan(planId, bearerToken, idempotencyKey),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.execution })
      void qc.invalidateQueries({ queryKey: queryKeys.cluster })
    },
  })
}

export function useProposeRollbackMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      runId,
      reason,
      bearerToken,
    }: {
      runId: string
      reason: string
      bearerToken: string
    }) => apiClient.proposeRollback(runId, reason, bearerToken),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.execution })
    },
  })
}

export function useDecideRollbackMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      rollbackId,
      action,
      comment,
      bearerToken,
    }: {
      rollbackId: string
      action: 'approve' | 'reject'
      comment: string
      bearerToken: string
    }) => apiClient.decideRollback(rollbackId, action, comment, bearerToken),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.execution })
      void qc.invalidateQueries({ queryKey: queryKeys.cluster })
    },
  })
}

export function useOrchestrationOverviewQuery() {
  return useQuery({
    queryKey: queryKeys.orchestration,
    queryFn: apiClient.getOrchestrationOverview,
    refetchInterval: 10_000,
  })
}

export function useUpdateOrchestrationPolicyMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      payload,
      bearerToken,
    }: {
      payload: OrchestrationPolicyConfig
      bearerToken: string
    }) => apiClient.updateOrchestrationPolicy(payload, bearerToken),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.orchestration })
    },
  })
}

export function useRunOrchestrationCycleMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: {
      scenario: string
      trigger_type: string
      target_deployment?: string
      bypass_cooldown?: boolean
    }) => apiClient.runOrchestrationCycle(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.orchestration })
      void qc.invalidateQueries({ queryKey: queryKeys.agent })
      void qc.invalidateQueries({ queryKey: queryKeys.execution })
    },
  })
}

export function useRunOrchestrationExperimentMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: {
      scenario: string
      request_count: number
      concurrency: number
      seed: number
      repeat_seeds: number
    }) => apiClient.runOrchestrationExperiment(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.orchestration })
    },
  })
}
