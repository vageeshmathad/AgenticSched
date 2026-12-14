import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '@/api/client'
import type { PlatformSettingsPayload } from '@/types/api'

export const queryKeys = {
  health: ['health'] as const,
  readiness: ['readiness'] as const,
  systemStatus: ['systemStatus'] as const,
  cluster: ['cluster'] as const,
  services: ['services'] as const,
  chains: ['chains'] as const,
  settings: ['settings'] as const,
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
