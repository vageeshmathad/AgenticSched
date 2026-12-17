import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type {
  ClusterOverviewResponse,
  MonitoringOverviewResponse,
  ServiceRegistryResponse,
  SystemStatusResponse,
} from '@/types/api'

interface SubsystemRow {
  name: string
  detail: string
  statusLabel: string
  variant: 'actual' | 'active' | 'simulated' | 'unavailable'
  to: string
}

export function SubsystemReadiness({
  sys,
  cluster,
  registry,
  monitoring,
}: {
  sys: SystemStatusResponse
  cluster?: ClusterOverviewResponse
  registry?: ServiceRegistryResponse
  monitoring?: MonitoringOverviewResponse
}) {
  const k8sReady = Boolean(cluster?.reachable)
  const promReady = Boolean(sys.prometheus_reachable)
  const deployedServices = registry?.deployed_count ?? 0
  const totalServices = registry?.blueprint_count ?? 14
  const targetsUp = monitoring?.freshness.targets_up ?? 0
  const targetsTotal = monitoring?.freshness.targets_total ?? 0

  const subsystems: SubsystemRow[] = [
    {
      name: 'Kubernetes Cluster',
      detail: k8sReady
        ? `${cluster?.node_count ?? 0} nodes · ${cluster?.pod_count ?? 0} pods in ${cluster?.namespace ?? 'ecommerce'}`
        : `Context '${cluster?.context ?? 'kind-agenticsched'}' unreachable`,
      statusLabel: k8sReady ? 'Connected' : 'Offline',
      variant: k8sReady ? 'actual' : 'unavailable',
      to: '/cluster',
    },
    {
      name: 'E-Commerce Service Mesh',
      detail: `${deployedServices}/${totalServices} microservices running across 5 service chains`,
      statusLabel: deployedServices === totalServices ? 'All Ready' : deployedServices > 0 ? 'Partial' : 'Not Deployed',
      variant: deployedServices === totalServices ? 'actual' : deployedServices > 0 ? 'simulated' : 'unavailable',
      to: '/microservices',
    },
    {
      name: 'Telemetry & Prometheus',
      detail:
        promReady && targetsTotal > 0
          ? `${targetsUp}/${targetsTotal} scrape targets UP (Node Exporter, cAdvisor, Services)`
          : promReady
            ? 'Prometheus API ready and collecting snapshots'
            : 'Prometheus endpoint unreachable on configured URL',
      statusLabel: promReady ? 'Ready' : 'Offline',
      variant: promReady ? 'actual' : 'unavailable',
      to: '/monitoring',
    },
    {
      name: 'Interference & Load Forecasting',
      detail: 'Pairwise s_ab profiler, EWMA online updates, Moving Average, Holt-Winters & GRU/LSTM',
      statusLabel: k8sReady ? 'Ready' : 'Local Only',
      variant: k8sReady ? 'actual' : 'active',
      to: '/interference',
    },
    {
      name: 'Multi-Objective Optimizer',
      detail: 'NSGA-II Pareto solver, HiGHS MILP reference, and Greedy baseline (proposal-only)',
      statusLabel: 'Active',
      variant: 'active',
      to: '/optimization',
    },
    {
      name: 'Agentic AI Supervisor',
      detail: sys.llm_key_configured
        ? `Tool-calling supervisor via ${sys.llm_provider} with 11-point guardrail validation`
        : 'Deterministic rule-fallback mode with 11 whitelisted tools & RBAC review',
      statusLabel: 'Proposal Only',
      variant: 'active',
      to: '/agentic-ai',
    },
    {
      name: 'Request-Level Scheduler',
      detail: '6-class server classification, anti-spoofing, bounded queue & parallel DAG tracing',
      statusLabel: 'Active',
      variant: 'active',
      to: '/scheduling',
    },
    {
      name: 'Controlled Execution & Orchestrator',
      detail: 'SHA-256 plan binding, 16-point pre-execution checks, human JWT approval & rollback',
      statusLabel: k8sReady ? 'Armed (Approval)' : 'Cluster Offline',
      variant: k8sReady ? 'actual' : 'unavailable',
      to: '/execution',
    },
  ]

  const readyCount = subsystems.filter((s) => s.variant === 'actual' || s.variant === 'active').length

  return (
    <Card className="lg:col-span-3">
      <CardHeader>
        <div>
          <CardTitle>Platform Subsystems</CardTitle>
          <CardDescription>
            Operational readiness across cluster, telemetry, scheduling, and control planes
          </CardDescription>
        </div>
        <Badge variant={k8sReady && promReady ? 'actual' : 'active'}>
          {readyCount}/{subsystems.length} Operational
        </Badge>
      </CardHeader>
      <CardContent className="max-h-72 overflow-y-auto">
        <ul className="divide-y divide-border">
          {subsystems.map((item) => (
            <li key={item.name} className="flex items-center justify-between gap-3 py-2.5">
              <div className="min-w-0">
                <Link
                  to={item.to}
                  className="inline-flex items-center gap-1 text-xs font-medium text-foreground hover:text-primary hover:underline"
                >
                  <span className="truncate">{item.name}</span>
                  <ArrowUpRight className="h-3 w-3 shrink-0 text-muted-foreground" />
                </Link>
                <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{item.detail}</p>
              </div>
              <Badge variant={item.variant} className="shrink-0">
                {item.statusLabel}
              </Badge>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}
