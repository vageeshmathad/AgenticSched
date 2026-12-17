import { useEffect, useState, type FormEvent } from 'react'
import { Activity, Gauge, Play, Square, Users } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import {
  useStartWorkloadMutation,
  useStopWorkloadMutation,
  useWorkloadOverviewQuery,
} from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState, SuccessBanner } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'
import type { BackgroundJobType, ScenarioName, WorkloadStartRequest } from '@/types/api'

const BACKGROUND_OPTIONS: { value: BackgroundJobType; label: string }[] = [
  { value: 'cpu_intensive', label: 'CPU Intensive' },
  { value: 'memory_intensive', label: 'Memory Intensive' },
  { value: 'io_intensive', label: 'Disk I/O Intensive' },
  { value: 'network_intensive', label: 'Network Intensive' },
]

export function WorkloadsPage() {
  const overviewQuery = useWorkloadOverviewQuery()
  const startMutation = useStartWorkloadMutation()
  const stopMutation = useStopWorkloadMutation()

  const [form, setForm] = useState<WorkloadStartRequest>({
    scenario: 'steady',
    concurrent_users: 8,
    spawn_rate: 4,
    duration_sec: 20,
    seed: 42,
    background_jobs: ['cpu_intensive', 'io_intensive'],
    background_intensity: 1,
    target_url: 'http://127.0.0.1:18080',
  })
  const [clientError, setClientError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const scenarios = overviewQuery.data?.scenarios ?? []
  const selectedScenario = scenarios.find((s) => s.name === form.scenario)

  useEffect(() => {
    if (selectedScenario) {
      setForm((prev) => ({
        ...prev,
        background_jobs: selectedScenario.default_background_jobs,
      }))
    }
  }, [selectedScenario?.name]) // eslint-disable-line react-hooks/exhaustive-deps

  if (overviewQuery.isLoading) {
    return <LoadingState label="Loading workload generator and execution history..." />
  }

  if (overviewQuery.isError || !overviewQuery.data) {
    return (
      <ErrorState
        title="Workload service unavailable"
        message={
          overviewQuery.error instanceof Error
            ? overviewQuery.error.message
            : 'Unable to reach /api/v1/workloads/overview'
        }
        onRetry={() => void overviewQuery.refetch()}
      />
    )
  }

  const { active_run: activeRun, history, limits, provenance } = overviewQuery.data
  const displayRun = activeRun ?? history[0] ?? null

  const toggleBgJob = (job: BackgroundJobType) => {
    setForm((prev) => {
      const exists = prev.background_jobs.includes(job)
      return {
        ...prev,
        background_jobs: exists
          ? prev.background_jobs.filter((j) => j !== job)
          : [...prev.background_jobs, job],
      }
    })
  }

  const handleStart = (e: FormEvent) => {
    e.preventDefault()
    setClientError(null)
    setNotice(null)

    if (form.concurrent_users < 1 || form.concurrent_users > limits.max_concurrent_users) {
      setClientError(
        `Concurrent users must be between 1 and ${limits.max_concurrent_users}.`,
      )
      return
    }
    if (form.duration_sec < 5 || form.duration_sec > limits.max_duration_sec) {
      setClientError(`Duration must be between 5 and ${limits.max_duration_sec} seconds.`)
      return
    }

    startMutation.mutate(form, {
      onSuccess: (run) => {
        setNotice(`Started Locust run '${run.id}' (${run.scenario}, seed=${run.seed}).`)
      },
    })
  }

  const perClassData = displayRun
    ? Object.entries(displayRun.per_class).map(([name, m]) => ({
        name,
        rps: m.rps,
        p95: m.p95_latency_ms,
        requests: m.requests,
        failures: m.failures,
      }))
    : []

  return (
    <div className="space-y-6">
      <PageHeader
        title="Workload Management"
        description="Configurable Locust traffic generator executing synthetic user journeys & stressors against live Kind pods."
        provenance={provenance}
        actions={
          activeRun ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => stopMutation.mutate(activeRun.id)}
              disabled={stopMutation.isPending}
              className="border-rose-500/40 text-rose-400 hover:bg-rose-500/10"
            >
              <Square className="h-3.5 w-3.5" />
              {stopMutation.isPending ? 'Stopping...' : `Stop ${activeRun.id}`}
            </Button>
          ) : undefined
        }
      />

      {notice && <SuccessBanner message={notice} />}
      {(clientError || startMutation.isError || stopMutation.isError) && (
        <ErrorState
          title="Workload control error"
          message={
            clientError ??
            (startMutation.error instanceof Error
              ? startMutation.error.message
              : stopMutation.error instanceof Error
                ? stopMutation.error.message
                : 'Workload request failed')
          }
        />
      )}

      {/* Configuration & Launch Card */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Scenario Configuration</CardTitle>
            <CardDescription>
              Reproducible seeded Locust runs capped at {limits.max_concurrent_users} concurrent users and{' '}
              {limits.max_duration_sec}s duration.
            </CardDescription>
          </div>
          <Badge variant={activeRun ? 'actual' : 'default'}>
            {activeRun ? `Running: ${activeRun.id}` : 'Idle'}
          </Badge>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleStart} noValidate className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <label className="space-y-1.5 text-xs">
                <span className="font-medium text-muted-foreground">Traffic Scenario</span>
                <select
                  aria-label="Traffic Scenario"
                  value={form.scenario}
                  onChange={(e) =>
                    setForm({ ...form, scenario: e.target.value as ScenarioName })
                  }
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground"
                >
                  {scenarios.map((sc) => (
                    <option key={sc.name} value={sc.name}>
                      {sc.title}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1.5 text-xs">
                <span className="font-medium text-muted-foreground">
                  Concurrent Users (1–{limits.max_concurrent_users})
                </span>
                <input
                  type="number"
                  aria-label="Concurrent Users"
                  min={1}
                  max={limits.max_concurrent_users}
                  value={form.concurrent_users}
                  onChange={(e) =>
                    setForm({ ...form, concurrent_users: Number(e.target.value) })
                  }
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                />
              </label>

              <label className="space-y-1.5 text-xs">
                <span className="font-medium text-muted-foreground">
                  Spawn Rate (users/s, 1–{limits.max_spawn_rate})
                </span>
                <input
                  type="number"
                  aria-label="Spawn Rate"
                  min={1}
                  max={limits.max_spawn_rate}
                  value={form.spawn_rate}
                  onChange={(e) => setForm({ ...form, spawn_rate: Number(e.target.value) })}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                />
              </label>

              <label className="space-y-1.5 text-xs">
                <span className="font-medium text-muted-foreground">
                  Duration (sec, 5–{limits.max_duration_sec})
                </span>
                <input
                  type="number"
                  aria-label="Duration Seconds"
                  min={5}
                  max={limits.max_duration_sec}
                  value={form.duration_sec}
                  onChange={(e) => setForm({ ...form, duration_sec: Number(e.target.value) })}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                />
              </label>

              <label className="space-y-1.5 text-xs">
                <span className="font-medium text-muted-foreground">Random Seed</span>
                <input
                  type="number"
                  aria-label="Random Seed"
                  min={0}
                  value={form.seed}
                  onChange={(e) => setForm({ ...form, seed: Number(e.target.value) })}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                />
              </label>

              <label className="space-y-1.5 text-xs">
                <span className="font-medium text-muted-foreground">
                  Background Stressor Intensity (1–5)
                </span>
                <input
                  type="number"
                  aria-label="Stressor Intensity"
                  min={1}
                  max={5}
                  value={form.background_intensity}
                  onChange={(e) =>
                    setForm({ ...form, background_intensity: Number(e.target.value) })
                  }
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                />
              </label>
            </div>

            {selectedScenario && (
              <div className="rounded-lg border border-border bg-muted/30 p-3 text-xs">
                <p className="text-foreground">{selectedScenario.description}</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {Object.entries(selectedScenario.task_weights).map(([k, w]) => (
                    <span
                      key={k}
                      className="rounded bg-card px-2 py-0.5 font-mono text-[11px] text-muted-foreground border border-border"
                    >
                      {k}: {w}%
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-xs font-medium text-muted-foreground">
                  Background Jobs:
                </span>
                {BACKGROUND_OPTIONS.map((opt) => (
                  <label key={opt.value} className="inline-flex items-center gap-1.5 text-xs cursor-pointer">
                    <input
                      type="checkbox"
                      checked={form.background_jobs.includes(opt.value)}
                      onChange={() => toggleBgJob(opt.value)}
                      className="rounded border-border"
                    />
                    <span className="text-foreground">{opt.label}</span>
                  </label>
                ))}
              </div>

              <Button
                type="submit"
                variant="primary"
                disabled={Boolean(activeRun) || startMutation.isPending}
              >
                <Play className="h-3.5 w-3.5" />
                {startMutation.isPending ? 'Launching Locust...' : 'Start Workload'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Latest / Active Run Telemetry */}
      {!displayRun ? (
        <EmptyState
          icon={<Gauge className="h-5 w-5" />}
          title="No workload runs executed yet"
          description="Configure a scenario above and click 'Start Workload' to launch Locust against the live Kubernetes e-commerce gateway."
        />
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label={`Run ${displayRun.id} (${displayRun.scenario})`}
              value={displayRun.status.toUpperCase()}
              subtext={`${displayRun.active_users} active / ${displayRun.concurrent_users} target users · seed ${displayRun.seed}`}
              icon={<Users className="h-4 w-4" />}
              tone={
                displayRun.status === 'running'
                  ? 'good'
                  : displayRun.status === 'failed'
                    ? 'bad'
                    : 'default'
              }
            />
            <MetricCard
              label="Measured Throughput"
              value={`${displayRun.throughput_rps.toFixed(1)} RPS`}
              subtext={`${displayRun.request_count.toLocaleString()} total requests`}
              icon={<Activity className="h-4 w-4" />}
            />
            <MetricCard
              label="Latency (Avg / P95)"
              value={`${displayRun.p95_latency_ms.toFixed(1)} ms`}
              subtext={`Mean ${displayRun.avg_latency_ms.toFixed(1)} ms`}
              icon={<Gauge className="h-4 w-4" />}
            />
            <MetricCard
              label="Errors & Failure Rate"
              value={`${(displayRun.failure_rate * 100).toFixed(2)}%`}
              subtext={`${displayRun.error_count} failed requests`}
              tone={displayRun.error_count > 0 ? 'warn' : 'good'}
            />
          </div>

          {perClassData.length > 0 && (
            <Card>
              <CardHeader>
                <div>
                  <CardTitle>Per-Request-Class Performance ({displayRun.id})</CardTitle>
                  <CardDescription>
                    Measured Locust RPS and P95 latency across user journeys and background operations
                  </CardDescription>
                </div>
                <Badge variant="synthetic">Synthetic Traffic · Measured HTTP</Badge>
              </CardHeader>
              <CardContent className="grid gap-6 lg:grid-cols-2">
                <div className="h-60 w-full min-w-0">
                  <ResponsiveContainer width="100%" height={240} minWidth={0}>
                    <BarChart data={perClassData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} unit=" ms" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f131a',
                          borderColor: '#1f2735',
                          borderRadius: '8px',
                          fontSize: '12px',
                        }}
                      />
                      <Bar
                        dataKey="p95"
                        name="P95 Latency (ms)"
                        fill="#3b82f6"
                        radius={[4, 4, 0, 0]}
                        isAnimationActive={false}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="pb-2 pr-3 font-medium">Class</th>
                        <th className="pb-2 pr-3 font-medium">Reqs</th>
                        <th className="pb-2 pr-3 font-medium">RPS</th>
                        <th className="pb-2 pr-3 font-medium">Avg ms</th>
                        <th className="pb-2 pr-3 font-medium">P95 ms</th>
                        <th className="pb-2 font-medium">Fail</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {perClassData.map((row) => (
                        <tr key={row.name}>
                          <td className="py-2 pr-3 font-mono text-foreground">{row.name}</td>
                          <td className="py-2 pr-3 font-mono">{row.requests}</td>
                          <td className="py-2 pr-3 font-mono">{row.rps.toFixed(1)}</td>
                          <td className="py-2 pr-3 font-mono">
                            {displayRun.per_class[row.name]?.avg_latency_ms.toFixed(1)}
                          </td>
                          <td className="py-2 pr-3 font-mono">{row.p95.toFixed(1)}</td>
                          <td className="py-2 font-mono">{row.failures}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* Execution History */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Workload Execution History ({history.length})</CardTitle>
            <CardDescription>Persisted Locust scenario runs stored in SQLAlchemy</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {history.length === 0 ? (
            <p className="text-xs text-muted-foreground">No historical workload runs recorded yet.</p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="pb-2 pr-3 font-medium">Run ID</th>
                  <th className="pb-2 pr-3 font-medium">Scenario</th>
                  <th className="pb-2 pr-3 font-medium">Status</th>
                  <th className="pb-2 pr-3 font-medium">Users</th>
                  <th className="pb-2 pr-3 font-medium">Seed</th>
                  <th className="pb-2 pr-3 font-medium">Requests</th>
                  <th className="pb-2 pr-3 font-medium">RPS</th>
                  <th className="pb-2 pr-3 font-medium">P95 ms</th>
                  <th className="pb-2 font-medium">Started</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {history.map((run) => (
                  <tr key={run.id}>
                    <td className="py-2 pr-3 font-mono">{run.id}</td>
                    <td className="py-2 pr-3">{run.scenario}</td>
                    <td className="py-2 pr-3">
                      <Badge
                        variant={
                          run.status === 'running'
                            ? 'actual'
                            : run.status === 'failed'
                              ? 'danger'
                              : run.status === 'stopped'
                                ? 'simulated'
                                : 'default'
                        }
                      >
                        {run.status}
                      </Badge>
                    </td>
                    <td className="py-2 pr-3 font-mono">{run.concurrent_users}</td>
                    <td className="py-2 pr-3 font-mono">{run.seed}</td>
                    <td className="py-2 pr-3 font-mono">{run.request_count}</td>
                    <td className="py-2 pr-3 font-mono">{run.throughput_rps.toFixed(1)}</td>
                    <td className="py-2 pr-3 font-mono">{run.p95_latency_ms.toFixed(1)}</td>
                    <td className="py-2 font-mono text-muted-foreground">
                      {formatTimestamp(run.started_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
