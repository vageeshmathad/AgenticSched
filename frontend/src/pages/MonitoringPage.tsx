import { useState } from 'react'
import { Activity, AlertTriangle, Cpu, Database, Network, RefreshCw, Server } from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useCollectMonitoringMutation, useMonitoringOverviewQuery } from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'
import type { TimeWindow } from '@/types/api'

function fmtOpt(value: number | null | undefined, suffix = '', digits = 1): string {
  if (value === null || value === undefined) return 'Unavailable'
  return `${value.toFixed(digits)}${suffix}`
}

function fmtBps(bps: number | null | undefined): string {
  if (bps === null || bps === undefined) return 'Unavailable'
  if (bps >= 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(2)} MB/s`
  if (bps >= 1024) return `${(bps / 1024).toFixed(1)} KB/s`
  return `${bps.toFixed(0)} B/s`
}

export function MonitoringPage() {
  const [windowSel, setWindowSel] = useState<TimeWindow>('5m')
  const [autoRefresh, setAutoRefresh] = useState(true)

  const monitoringQuery = useMonitoringOverviewQuery(windowSel, autoRefresh)
  const collectMutation = useCollectMonitoringMutation(windowSel)

  if (monitoringQuery.isLoading) {
    return <LoadingState label="Querying Prometheus, Node Exporter, and cAdvisor telemetry..." />
  }

  if (monitoringQuery.isError || !monitoringQuery.data) {
    return (
      <ErrorState
        title="Monitoring API error"
        message={
          monitoringQuery.error instanceof Error
            ? monitoringQuery.error.message
            : 'Unable to reach /api/v1/monitoring/overview'
        }
        onRetry={() => void monitoringQuery.refetch()}
      />
    )
  }

  const data = monitoringQuery.data
  const { freshness, cluster_summary: summary } = data

  const chartHistory = data.history.map((pt) => ({
    time: formatTimestamp(pt.timestamp),
    cpu: pt.cpu_percent,
    mem: pt.memory_percent,
    rps: pt.rps,
    p95: pt.p95_latency_ms,
    mean: pt.mean_latency_ms,
  }))

  const nodeChart = data.nodes.map((n) => ({
    node: n.node.replace('agenticsched-', ''),
    cpu: n.cpu_percent ?? 0,
    mem: n.memory_percent ?? 0,
  }))

  // Group scrape targets by job for clean high-signal overview
  const targetGroups = Object.values(
    data.targets.reduce<Record<string, { job: string; up: number; down: number }>>((acc, t) => {
      if (!acc[t.job]) acc[t.job] = { job: t.job, up: 0, down: 0 }
      if (t.health === 'up') acc[t.job].up += 1
      else acc[t.job].down += 1
      return acc
    }, {}),
  )

  return (
    <div className="space-y-6">
      <PageHeader
        title="Live Monitoring & Observability"
        description="Prometheus, Node Exporter, cAdvisor, and pod /metrics telemetry (distinct from synthetic Locust client stats)."
        provenance={data.provenance}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex rounded-lg border border-border bg-card p-0.5">
              {(['1m', '5m', '15m', '1h'] as const).map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setWindowSel(w)}
                  className={`rounded-md px-2.5 py-1 text-xs font-mono transition-colors cursor-pointer ${
                    windowSel === w
                      ? 'bg-primary text-primary-foreground'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {w}
                </button>
              ))}
            </div>
            <Button
              size="sm"
              variant={autoRefresh ? 'secondary' : 'ghost'}
              onClick={() => setAutoRefresh((prev) => !prev)}
            >
              {autoRefresh ? 'Auto: 10s' : 'Auto: Paused'}
            </Button>
            <Button
              size="sm"
              variant="primary"
              onClick={() => collectMutation.mutate()}
              disabled={collectMutation.isPending}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${collectMutation.isPending ? 'animate-spin' : ''}`} />
              Snapshot
            </Button>
          </div>
        }
      />

      {/* Freshness & Provenance Bar */}
      <Card>
        <CardContent className="flex flex-col gap-3 py-3.5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2.5 text-xs">
            <Badge variant={freshness.prometheus_reachable ? 'actual' : 'danger'}>
              {freshness.prometheus_reachable ? 'Prometheus UP' : 'Prometheus Offline'}
            </Badge>
            <Badge variant={freshness.fresh ? 'actual' : 'simulated'}>
              Targets: {freshness.targets_up}/{freshness.targets_total} UP
            </Badge>
            <span className="font-mono text-muted-foreground">
              Scrape Age:{' '}
              {freshness.latest_scrape_age_sec !== null
                ? `${freshness.latest_scrape_age_sec}s`
                : 'Unavailable'}
            </span>
            <span className="font-mono text-muted-foreground">
              Collected: {formatTimestamp(freshness.collected_at)}
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {targetGroups.map((g) => (
              <Badge key={g.job} variant={g.down === 0 ? 'actual' : 'danger'}>
                {g.job}: {g.up}/{g.up + g.down}
              </Badge>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Alerts */}
      {data.alerts.length > 0 && (
        <Card className="border-amber-500/30">
          <CardHeader>
            <div>
              <CardTitle>Active Monitoring Alerts ({data.alerts.length})</CardTitle>
              <CardDescription>Threshold and scrape-target checks</CardDescription>
            </div>
            <AlertTriangle className="h-4 w-4 text-amber-400" />
          </CardHeader>
          <CardContent className="space-y-2">
            {data.alerts.map((al, idx) => (
              <div
                key={`${al.source}-${idx}`}
                className="flex items-start justify-between gap-3 rounded-lg border border-border bg-muted/30 px-3 py-2 text-xs"
              >
                <div>
                  <span className="font-medium text-foreground">{al.title}</span>
                  <p className="text-muted-foreground">{al.detail}</p>
                </div>
                <Badge variant={al.severity === 'critical' ? 'danger' : 'simulated'}>
                  {al.severity}
                </Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* KPI Strip: Infrastructure vs Application Telemetry */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          label="Cluster CPU (Node Exporter)"
          value={fmtOpt(data.cluster_cpu_percent, '%')}
          subtext={`${data.nodes.length} nodes · ${windowSel} rate`}
          icon={<Cpu className="h-4 w-4" />}
        />
        <MetricCard
          label="Cluster Memory (Node Exporter)"
          value={fmtOpt(data.cluster_memory_percent, '%')}
          subtext={`Net RX ${fmtBps(data.cluster_network_rx_bps)}`}
          icon={<Network className="h-4 w-4" />}
        />
        <MetricCard
          label="Gateway Throughput (Pod /metrics)"
          value={fmtOpt(summary.throughput_rps, ' RPS', 2)}
          subtext={
            summary.total_requests !== null
              ? `${summary.total_requests.toFixed(0)} cumulative reqs`
              : 'Unavailable'
          }
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="Gateway Latency (Mean / P95)"
          value={fmtOpt(summary.p95_latency_ms, ' ms')}
          subtext={`Mean: ${fmtOpt(summary.mean_latency_ms, ' ms')}`}
          icon={<Server className="h-4 w-4" />}
        />
        <MetricCard
          label="Gateway Error Rate"
          value={
            summary.error_rate !== null
              ? `${(summary.error_rate * 100).toFixed(2)}%`
              : 'Unavailable'
          }
          subtext={
            summary.error_count !== null ? `${summary.error_count} errors` : 'Unavailable'
          }
          tone={
            summary.error_rate === null
              ? 'default'
              : summary.error_rate > 0.05
                ? 'bad'
                : 'good'
          }
          icon={<Database className="h-4 w-4" />}
        />
      </div>

      {/* Historical Charts */}
      {!freshness.prometheus_reachable ? (
        <EmptyState
          title="Prometheus telemetry unavailable"
          description="Live infrastructure and pod metrics cannot be retrieved while Prometheus is unreachable. No fabricated values are displayed."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Cluster CPU &amp; Memory History</CardTitle>
                <CardDescription>Node Exporter time series ({windowSel} rate window)</CardDescription>
              </div>
              <Badge variant="actual">Infrastructure</Badge>
            </CardHeader>
            <CardContent className="h-64 w-full min-w-0">
              {chartHistory.length === 0 ? (
                <p className="text-xs text-muted-foreground">Collecting initial Prometheus samples...</p>
              ) : (
                <ResponsiveContainer width="100%" height={224} minWidth={0}>
                  <AreaChart data={chartHistory}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                    <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                    <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f131a',
                        borderColor: '#1f2735',
                        borderRadius: '8px',
                        fontSize: '12px',
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="cpu"
                      name="CPU %"
                      stroke="#3b82f6"
                      fill="#3b82f6"
                      fillOpacity={0.18}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="mem"
                      name="Memory %"
                      stroke="#10b981"
                      fill="#10b981"
                      fillOpacity={0.14}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Application Throughput &amp; P95 Latency</CardTitle>
                <CardDescription>Gateway /metrics time series ({windowSel} rate window)</CardDescription>
              </div>
              <Badge variant="actual">Application</Badge>
            </CardHeader>
            <CardContent className="h-64 w-full min-w-0">
              {chartHistory.length === 0 ? (
                <p className="text-xs text-muted-foreground">Collecting initial Prometheus samples...</p>
              ) : (
                <ResponsiveContainer width="100%" height={224} minWidth={0}>
                  <LineChart data={chartHistory}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                    <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                    <YAxis yAxisId="left" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                    <YAxis yAxisId="right" orientation="right" unit=" ms" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f131a',
                        borderColor: '#1f2735',
                        borderRadius: '8px',
                        fontSize: '12px',
                      }}
                    />
                    <Line
                      yAxisId="left"
                      type="monotone"
                      dataKey="rps"
                      name="Throughput (RPS)"
                      stroke="#38bdf8"
                      dot={false}
                      isAnimationActive={false}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="p95"
                      name="P95 Latency (ms)"
                      stroke="#f59e0b"
                      dot={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Node Utilization */}
      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div>
              <CardTitle>Node Resource Comparison</CardTitle>
              <CardDescription>CPU vs Memory % per Kind node</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="h-60 w-full min-w-0">
            <ResponsiveContainer width="100%" height={216} minWidth={0}>
              <BarChart data={nodeChart}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                <XAxis dataKey="node" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f131a',
                    borderColor: '#1f2735',
                    borderRadius: '8px',
                    fontSize: '12px',
                  }}
                />
                <Bar dataKey="cpu" name="CPU %" fill="#3b82f6" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="mem" name="Mem %" fill="#10b981" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader>
            <div>
              <CardTitle>Node Telemetry ({data.nodes.length})</CardTitle>
              <CardDescription>Node Exporter CPU, memory, network &amp; disk I/O</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="pb-2 pr-3 font-medium">Node</th>
                  <th className="pb-2 pr-3 font-medium">CPU</th>
                  <th className="pb-2 pr-3 font-medium">Memory</th>
                  <th className="pb-2 pr-3 font-medium">Net RX / TX</th>
                  <th className="pb-2 font-medium">Disk R / W</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.nodes.map((n) => (
                  <tr key={n.node}>
                    <td className="py-2 pr-3 font-mono">{n.node}</td>
                    <td className="py-2 pr-3 font-mono">{fmtOpt(n.cpu_percent, '%')}</td>
                    <td className="py-2 pr-3 font-mono">
                      {fmtOpt(n.memory_percent, '%')}
                    </td>
                    <td className="py-2 pr-3 font-mono text-muted-foreground">
                      {fmtBps(n.network_rx_bps)} / {fmtBps(n.network_tx_bps)}
                    </td>
                    <td className="py-2 font-mono text-muted-foreground">
                      {fmtBps(n.disk_read_bps)} / {fmtBps(n.disk_write_bps)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      </div>

      {/* Service Chains & Inter-Service Traffic */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Service-Chain End-to-End Performance</CardTitle>
              <CardDescription>Measured at API Gateway across priority tiers</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="pb-2 pr-3 font-medium">Chain</th>
                  <th className="pb-2 pr-3 font-medium">Priority</th>
                  <th className="pb-2 pr-3 font-medium">Reqs</th>
                  <th className="pb-2 pr-3 font-medium">Mean</th>
                  <th className="pb-2 pr-3 font-medium">P95</th>
                  <th className="pb-2 font-medium">SLA</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.chains.map((c) => (
                  <tr key={c.chain}>
                    <td className="py-2 pr-3 font-mono">{c.chain}</td>
                    <td className="py-2 pr-3">
                      <Badge variant={c.priority_class === 'critical' ? 'danger' : 'default'}>
                        {c.priority_class}
                      </Badge>
                    </td>
                    <td className="py-2 pr-3 font-mono">{fmtOpt(c.request_count, '', 0)}</td>
                    <td className="py-2 pr-3 font-mono">{fmtOpt(c.mean_latency_ms, ' ms')}</td>
                    <td className="py-2 pr-3 font-mono">{fmtOpt(c.p95_latency_ms, ' ms')}</td>
                    <td className="py-2">
                      {c.sla_target_ms ? (
                        <Badge variant={c.sla_breached ? 'danger' : 'actual'}>
                          {c.sla_breached ? 'Breached' : `OK (<${c.sla_target_ms}ms)`}
                        </Badge>
                      ) : (
                        <span className="text-muted-foreground">Best-effort</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Service-to-Service Traffic ({data.service_edges.length} edges)</CardTitle>
              <CardDescription>Downstream calls measured by ecommerce_downstream_requests_total</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="max-h-72 overflow-y-auto">
            {data.service_edges.length === 0 ? (
              <p className="text-xs text-muted-foreground">No service-to-service traffic observed yet.</p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="pb-2 pr-3 font-medium">Edge</th>
                    <th className="pb-2 pr-3 font-medium">Requests</th>
                    <th className="pb-2 pr-3 font-medium">RPS</th>
                    <th className="pb-2 font-medium">Errors</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data.service_edges.map((e) => (
                    <tr key={`${e.source_service}->${e.target_service}`}>
                      <td className="py-1.5 pr-3 font-mono">
                        {e.source_service} → {e.target_service}
                      </td>
                      <td className="py-1.5 pr-3 font-mono">{e.request_count}</td>
                      <td className="py-1.5 pr-3 font-mono">{fmtOpt(e.rps, '', 2)}</td>
                      <td className="py-1.5 font-mono">{e.error_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Microservice Performance & Pod Resource Tables */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Pod Container Telemetry ({data.pods.length} pods)</CardTitle>
            <CardDescription>
              cAdvisor CPU, working-set memory, network, and filesystem I/O paired with Kubernetes Pod health
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="pb-2 pr-3 font-medium">Pod</th>
                <th className="pb-2 pr-3 font-medium">Node</th>
                <th className="pb-2 pr-3 font-medium">Health</th>
                <th className="pb-2 pr-3 font-medium">Restarts</th>
                <th className="pb-2 pr-3 font-medium">CPU Cores</th>
                <th className="pb-2 pr-3 font-medium">Memory</th>
                <th className="pb-2 font-medium">Net RX / TX</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.pods.map((p) => (
                <tr key={p.pod}>
                  <td className="py-2 pr-3 font-mono">{p.pod}</td>
                  <td className="py-2 pr-3 font-mono text-muted-foreground">{p.node ?? '—'}</td>
                  <td className="py-2 pr-3">
                    <Badge variant={p.ready ? 'actual' : 'danger'}>{p.phase}</Badge>
                  </td>
                  <td className="py-2 pr-3 font-mono">{p.restarts}</td>
                  <td className="py-2 pr-3 font-mono">{fmtOpt(p.cpu_cores, '', 4)}</td>
                  <td className="py-2 pr-3 font-mono">{fmtOpt(p.memory_mb, ' MB')}</td>
                  <td className="py-2 font-mono text-muted-foreground">
                    {fmtBps(p.network_rx_bps)} / {fmtBps(p.network_tx_bps)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      {/* Honest Limitations Footer */}
      <Card>
        <CardContent className="py-3.5 text-[11px] text-muted-foreground">
          <span className="font-semibold text-foreground">Measurement Provenance &amp; Scope: </span>
          {data.limitations.join(' ')}
        </CardContent>
      </Card>
    </div>
  )
}
