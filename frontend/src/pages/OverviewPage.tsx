import { Activity, Cpu, Database, HardDrive, Layers, Server } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useClusterOverviewQuery, useServiceRegistryQuery, useSystemStatusQuery } from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge, ProvenanceBadge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorState, LoadingState } from '@/components/ui/states'
import { formatTimestamp, formatUptime } from '@/lib/utils'

export function OverviewPage() {
  const statusQuery = useSystemStatusQuery()
  const clusterQuery = useClusterOverviewQuery()
  const registryQuery = useServiceRegistryQuery()

  if (statusQuery.isLoading) {
    return <LoadingState label="Loading control-plane status..." />
  }

  if (statusQuery.isError || !statusQuery.data) {
    return (
      <ErrorState
        title="Backend control plane unreachable"
        message={
          statusQuery.error instanceof Error
            ? statusQuery.error.message
            : 'Unable to reach /api/v1/system/status.'
        }
        onRetry={() => void statusQuery.refetch()}
      />
    )
  }

  const sys = statusQuery.data
  const cluster = clusterQuery.data
  const registry = registryQuery.data

  const hostResourceChart = [
    {
      resource: 'Host CPU',
      used: sys.host_metrics.cpu_percent,
      available: Math.max(0, Number((100 - sys.host_metrics.cpu_percent).toFixed(1))),
    },
    {
      resource: 'Host Memory',
      used: sys.host_metrics.memory_percent,
      available: Math.max(0, Number((100 - sys.host_metrics.memory_percent).toFixed(1))),
    },
  ]

  const completedPhases = sys.phases.filter((p) => p.status === 'completed').length

  return (
    <div className="space-y-6">
      <PageHeader
        title="Platform Overview"
        description="Real-time control-plane health, infrastructure connectivity, and phase implementation status."
        provenance={sys.provenance}
      />

      {/* Primary KPI Row */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Control Plane API"
          value="Healthy"
          subtext={`Uptime ${formatUptime(sys.uptime_seconds)} · v${sys.version}`}
          icon={<Activity className="h-4 w-4" />}
          tone="good"
        />
        <MetricCard
          label="Relational Persistence"
          value={sys.database_connected ? 'Connected' : 'Disconnected'}
          subtext="SQLAlchemy configuration & audit log"
          icon={<Database className="h-4 w-4" />}
          tone={sys.database_connected ? 'good' : 'bad'}
        />
        <MetricCard
          label="Kubernetes Cluster"
          value={cluster?.reachable ? `${cluster.node_count} Nodes` : 'Unreachable'}
          subtext={
            cluster?.reachable
              ? `${cluster.pod_count} pods in ${cluster.namespace}`
              : `Context '${cluster?.context ?? 'kind-kind'}' offline (Phase 2)`
          }
          icon={<Server className="h-4 w-4" />}
          tone={cluster?.reachable ? 'good' : 'warn'}
        />
        <MetricCard
          label="Host Memory (Control Plane)"
          value={`${sys.host_metrics.memory_percent}%`}
          subtext={`${Math.round(sys.host_metrics.memory_used_mb)} / ${Math.round(sys.host_metrics.memory_total_mb)} MB · ${sys.host_metrics.cpu_count_logical} vCPU`}
          icon={<Cpu className="h-4 w-4" />}
        />
      </div>

      {/* Uninstrumented Cluster Telemetry Notice */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Cluster Workload & SLA Telemetry</CardTitle>
            <CardDescription>
              Throughput, P95 latency, SLA violations, and checkout success activate in Phases 2–4.
            </CardDescription>
          </div>
          <ProvenanceBadge provenance="unavailable" />
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: 'Active Requests / RPS', note: 'Pending Phase 3–4' },
              { label: 'Checkout P95 Latency', note: 'Pending Phase 2–4' },
              { label: 'SLA Violation Rate', note: 'Pending Phase 4–9' },
              { label: 'Checkout Success Rate', note: 'Pending Phase 2–4' },
            ].map((item) => (
              <div
                key={item.label}
                className="rounded-lg border border-dashed border-border bg-muted/20 px-3.5 py-3"
              >
                <div className="text-xs text-muted-foreground">{item.label}</div>
                <div className="mt-1 font-mono text-sm font-medium text-muted-foreground">
                  — Unavailable
                </div>
                <div className="mt-0.5 text-[11px] text-muted-foreground">{item.note}</div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Two-Column Diagnostic Grid */}
      <div className="grid gap-6 lg:grid-cols-5">
        {/* Control-Plane Host Chart */}
        <Card className="lg:col-span-2">
          <CardHeader>
            <div>
              <CardTitle>Control-Plane Host Resources</CardTitle>
              <CardDescription>Live psutil telemetry from FastAPI host</CardDescription>
            </div>
            <ProvenanceBadge provenance="actual" />
          </CardHeader>
          <CardContent>
            <div className="h-56 w-full min-w-0">
              <ResponsiveContainer width="100%" height={224} minWidth={0}>
                <BarChart data={hostResourceChart} layout="vertical" margin={{ left: 10, right: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis type="number" domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <YAxis type="category" dataKey="resource" width={88} tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f131a',
                      borderColor: '#1f2735',
                      borderRadius: '8px',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="used" name="Used %" stackId="a" fill="#3b82f6" radius={[4, 0, 0, 4]} />
                  <Bar dataKey="available" name="Free %" stackId="a" fill="#1f2735" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 border-t border-border pt-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Prometheus</span>
                <Badge variant={sys.prometheus_reachable ? 'actual' : 'unavailable'}>
                  {sys.prometheus_reachable ? 'Ready' : 'Offline (P4)'}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Agent LLM</span>
                <Badge variant={sys.llm_key_configured ? 'actual' : 'blueprint'}>
                  {sys.llm_key_configured ? sys.llm_provider : 'rule_fallback'}
                </Badge>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Phase Roadmap */}
        <Card className="lg:col-span-3">
          <CardHeader>
            <div>
              <CardTitle>Implementation Roadmap</CardTitle>
              <CardDescription>
                {completedPhases} completed · Phase {sys.current_phase} in progress ·{' '}
                {registry?.blueprint_count ?? 14} service blueprints registered
              </CardDescription>
            </div>
            <Badge variant="active">Phase {sys.current_phase} / 12</Badge>
          </CardHeader>
          <CardContent className="max-h-72 overflow-y-auto">
            <ul className="divide-y divide-border">
              {sys.phases.map((p) => (
                <li key={p.phase} className="flex items-start justify-between gap-3 py-2.5">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] text-muted-foreground">
                        P{p.phase}
                      </span>
                      <span className="truncate text-xs font-medium text-foreground">
                        {p.name}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">{p.summary}</p>
                  </div>
                  <Badge
                    variant={
                      p.status === 'completed'
                        ? 'actual'
                        : p.status === 'in_progress'
                          ? 'active'
                          : 'unavailable'
                    }
                    className="shrink-0 capitalize"
                  >
                    {p.status.replace('_', ' ')}
                  </Badge>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>

      {/* Recent Audit Events */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Recent Control-Plane Events</CardTitle>
            <CardDescription>Persisted SQLAlchemy audit trail</CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <HardDrive className="h-4 w-4 text-muted-foreground" />
            <Layers className="h-4 w-4 text-muted-foreground" />
          </div>
        </CardHeader>
        <CardContent>
          {sys.recent_events.length === 0 ? (
            <p className="text-xs text-muted-foreground">No control-plane events logged yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="pb-2 pr-4 font-medium">Time</th>
                    <th className="pb-2 pr-4 font-medium">Event</th>
                    <th className="pb-2 pr-4 font-medium">Source</th>
                    <th className="pb-2 font-medium">Message</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {sys.recent_events.map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-2 pr-4 font-mono text-[11px] text-muted-foreground whitespace-nowrap">
                        {formatTimestamp(ev.created_at)}
                      </td>
                      <td className="py-2 pr-4 whitespace-nowrap">
                        <Badge variant={ev.severity === 'warning' ? 'simulated' : 'default'}>
                          {ev.event_type}
                        </Badge>
                      </td>
                      <td className="py-2 pr-4 font-mono text-[11px] text-muted-foreground whitespace-nowrap">
                        {ev.source}
                      </td>
                      <td className="py-2 text-foreground">{ev.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
