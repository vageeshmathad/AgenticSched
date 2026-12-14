import { useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  GitBranch,
  ListOrdered,
  Play,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sliders,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  useRunSchedulingExperimentMutation,
  useSchedulingOverviewQuery,
  useSubmitScheduledRequestMutation,
  useUpdateSchedulingPolicyMutation,
} from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge, ProvenanceBadge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorState, LoadingState } from '@/components/ui/states'
import type {
  OptScenario,
  SchedulingPolicyConfig,
  SchedulingPolicyLiteral,
  SchedulingRequestOut,
} from '@/types/api'

const POLICY_OPTIONS: Array<{ value: SchedulingPolicyLiteral; label: string }> = [
  { value: 'fifo', label: 'FIFO (First-In First-Out)' },
  { value: 'strict_priority', label: 'Strict Priority' },
  { value: 'weighted_fair_queuing', label: 'Weighted Fair Queuing (WFQ)' },
  { value: 'earliest_deadline_first', label: 'Earliest Deadline First (EDF)' },
  { value: 'adaptive_priority', label: 'Adaptive Priority Scheduling' },
]

const SCENARIO_OPTIONS: Array<{ value: OptScenario; label: string }> = [
  { value: 'steady', label: 'Steady Traffic' },
  { value: 'flash_sale', label: 'Flash Sale' },
  { value: 'noisy_neighbour', label: 'Noisy Neighbour' },
  { value: 'high_priority_burst', label: 'High Priority Burst' },
  { value: 'gradual_drift', label: 'Gradual Drift' },
]

const ROUTE_OPTIONS = [
  { value: '/api/v1/checkout', label: 'Checkout (/api/v1/checkout)' },
  { value: '/api/v1/cart', label: 'Cart (/api/v1/cart)' },
  { value: '/api/v1/login', label: 'Login (/api/v1/login)' },
  { value: '/api/v1/search', label: 'Search (/api/v1/search)' },
  { value: '/api/v1/browse', label: 'Browse (/api/v1/browse)' },
  { value: '/api/v1/background', label: 'Background (/api/v1/background)' },
]

export function RequestSchedulingPage() {
  const { data, isLoading, error, refetch } = useSchedulingOverviewQuery()
  const updatePolicy = useUpdateSchedulingPolicyMutation()
  const submitRequest = useSubmitScheduledRequestMutation()
  const runExperiment = useRunSchedulingExperimentMutation()

  const [policyDraft, setPolicyDraft] = useState<SchedulingPolicyConfig | null>(null)
  const [routePath, setRoutePath] = useState('/api/v1/checkout')
  const [execMode, setExecMode] = useState<'simulated_chain' | 'live_gateway'>('simulated_chain')
  const [testSpoof, setTestSpoof] = useState(false)
  const [selectedReqId, setSelectedReqId] = useState<string | null>(null)

  const [expScenario, setExpScenario] = useState<OptScenario>('flash_sale')
  const [expCount, setExpCount] = useState(80)
  const [expConcurrency, setExpConcurrency] = useState(10)
  const [expSeed, setExpSeed] = useState(42)

  useEffect(() => {
    if (data?.active_policy && !policyDraft) {
      setPolicyDraft(data.active_policy)
    }
  }, [data?.active_policy, policyDraft])

  const selectedRequest: SchedulingRequestOut | null = useMemo(() => {
    if (!data?.recent_requests?.length) return null
    if (selectedReqId) {
      return data.recent_requests.find((r) => r.id === selectedReqId) ?? data.recent_requests[0]
    }
    return data.recent_requests[0]
  }, [data?.recent_requests, selectedReqId])

  const comparisonChartData = useMemo(() => {
    if (!data?.latest_comparison?.length) return []
    return data.latest_comparison.map((m) => ({
      policy: m.policy.replace(/_/g, ' '),
      p95_ms: Number(m.p95_latency_ms.toFixed(1)),
      checkout_pct: Number((m.checkout_success_rate * 100).toFixed(1)),
      fairness_pct: Number((m.jains_fairness_index * 100).toFixed(1)),
    }))
  }, [data?.latest_comparison])

  if (isLoading && !data) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Request-Level Scheduling Engine"
          description="Querying priority queues, active policy configuration, and fairness metrics."
        />
        <LoadingState label="Loading Request Scheduling Engine..." />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Request-Level Scheduling Engine"
          description="Trusted server-side classification, priority queues, and checkout protection."
        />
        <ErrorState
          message={error instanceof Error ? error.message : 'Unable to reach scheduling API.'}
          onRetry={() => void refetch()}
        />
      </div>
    )
  }

  const activeCfg = policyDraft ?? data.active_policy

  return (
    <div className="space-y-6">
      <PageHeader
        title="Request-Level Scheduling Engine"
        description="Trusted server-side classification, bounded priority queues, DAG-aware checkout protection, and Jain's fairness benchmarking. No autonomous Kubernetes mutations."
        provenance={data.provenance}
        actions={
          <Badge variant={data.queue.overload_active ? 'synthetic' : 'actual'}>
            {data.queue.overload_active
              ? 'Overload Backpressure Active'
              : `Active: ${data.active_policy.active_policy}`}
          </Badge>
        }
      />

      {/* A. Scheduling Overview KPIs */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <MetricCard
          label="Queue Depth"
          value={`${data.queue.total_depth} / ${data.queue.max_capacity}`}
          subtext={`Backend: ${data.queue.queue_backend}`}
          icon={<ListOrdered className="h-4 w-4" />}
          tone={data.queue.overload_active ? 'warn' : 'default'}
        />
        <MetricCard
          label="Requests Processed"
          value={String(data.total_requests_processed)}
          subtext={`Avg wait: ${data.mean_queue_wait_ms.toFixed(1)} ms`}
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="P95 Latency"
          value={`${data.p95_latency_ms.toFixed(1)} ms`}
          subtext="End-to-end across processed"
          icon={<Clock className="h-4 w-4" />}
        />
        <MetricCard
          label="Checkout SLA Compliance"
          value={`${(data.checkout_sla_compliance_rate * 100).toFixed(1)}%`}
          subtext="Target <= 600 ms"
          icon={<ShieldCheck className="h-4 w-4" />}
          tone={data.checkout_sla_compliance_rate >= 0.9 ? 'good' : 'warn'}
        />
        <MetricCard
          label="Admission Rejection"
          value={`${(data.admission_rejection_rate * 100).toFixed(1)}%`}
          subtext="Recorded overload/retry caps"
          icon={<ShieldAlert className="h-4 w-4" />}
          tone={data.admission_rejection_rate > 0.1 ? 'bad' : 'good'}
        />
      </div>

      {/* B. Request-Class Monitor + C. Policy Configuration */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Request-Class Monitor</CardTitle>
              <CardDescription>
                Server-assigned priorities across all 6 e-commerce request classes
              </CardDescription>
            </div>
            <ProvenanceBadge provenance={data.provenance} />
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-3">Class</th>
                    <th className="py-2 pr-3">Priority</th>
                    <th className="py-2 pr-3">Submitted</th>
                    <th className="py-2 pr-3">Completed</th>
                    <th className="py-2 pr-3">Rejected / Def</th>
                    <th className="py-2 pr-3">Avg Wait</th>
                    <th className="py-2">P95 Latency</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {data.per_class_metrics.map((cls) => (
                    <tr key={cls.request_class}>
                      <td className="py-2 pr-3 font-medium capitalize">{cls.request_class}</td>
                      <td className="py-2 pr-3 font-mono">{cls.priority}</td>
                      <td className="py-2 pr-3">{cls.submitted}</td>
                      <td className="py-2 pr-3 text-emerald-400">{cls.completed}</td>
                      <td className="py-2 pr-3 text-amber-400">
                        {cls.rejected} / {cls.deferred}
                      </td>
                      <td className="py-2 pr-3 font-mono">{cls.mean_wait_ms.toFixed(1)} ms</td>
                      <td className="py-2 font-mono">{cls.p95_latency_ms.toFixed(1)} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Policy Configuration</CardTitle>
              <CardDescription>
                Deterministic scheduling weights, capacity caps, and guardrails
              </CardDescription>
            </div>
            <Sliders className="h-4 w-4 text-cyan-400" />
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div>
              <label htmlFor="sched-active-policy" className="mb-1 block text-muted-foreground">
                Active Scheduling Policy
              </label>
              <select
                id="sched-active-policy"
                value={activeCfg.active_policy}
                onChange={(e) =>
                  setPolicyDraft({
                    ...activeCfg,
                    active_policy: e.target.value as SchedulingPolicyLiteral,
                  })
                }
                className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              >
                {POLICY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="sched-cap" className="mb-1 block text-muted-foreground">
                  Max Queue Capacity
                </label>
                <input
                  id="sched-cap"
                  type="number"
                  min={4}
                  max={1000}
                  value={activeCfg.max_queue_capacity}
                  onChange={(e) =>
                    setPolicyDraft({
                      ...activeCfg,
                      max_queue_capacity: Number(e.target.value) || 64,
                    })
                  }
                  className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
                />
              </div>
              <div>
                <label htmlFor="sched-overload" className="mb-1 block text-muted-foreground">
                  Overload Ratio
                </label>
                <input
                  id="sched-overload"
                  type="number"
                  step={0.05}
                  min={0.2}
                  max={0.98}
                  value={activeCfg.overload_threshold_ratio}
                  onChange={(e) =>
                    setPolicyDraft({
                      ...activeCfg,
                      overload_threshold_ratio: Number(e.target.value) || 0.75,
                    })
                  }
                  className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-4 pt-1">
              <label className="flex items-center gap-2 text-muted-foreground">
                <input
                  type="checkbox"
                  checked={activeCfg.protect_checkout}
                  onChange={(e) =>
                    setPolicyDraft({ ...activeCfg, protect_checkout: e.target.checked })
                  }
                />
                Protect Checkout
              </label>
              <label className="flex items-center gap-2 text-muted-foreground">
                <input
                  type="checkbox"
                  checked={activeCfg.background_defer_on_overload}
                  onChange={(e) =>
                    setPolicyDraft({
                      ...activeCfg,
                      background_defer_on_overload: e.target.checked,
                    })
                  }
                />
                Defer Background on Overload
              </label>
            </div>

            <Button
              type="button"
              onClick={() => updatePolicy.mutate(activeCfg)}
              disabled={updatePolicy.isPending}
              className="w-full"
            >
              {updatePolicy.isPending ? 'Saving Policy...' : 'Save Scheduling Policy'}
            </Button>
          </CardContent>
        </Card>
      </div>

      {/* D. Controlled Request Submission & E. Request Lifecycle Explorer */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Controlled Request Dispatch</CardTitle>
              <CardDescription>
                Submit a request through classification, admission control &amp; DAG chain
              </CardDescription>
            </div>
            <Play className="h-4 w-4 text-emerald-400" />
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div>
              <label htmlFor="sched-route" className="mb-1 block text-muted-foreground">
                Target Route
              </label>
              <select
                id="sched-route"
                value={routePath}
                onChange={(e) => setRoutePath(e.target.value)}
                className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              >
                {ROUTE_OPTIONS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="sched-exec-mode" className="mb-1 block text-muted-foreground">
                Execution Mode
              </label>
              <select
                id="sched-exec-mode"
                value={execMode}
                onChange={(e) =>
                  setExecMode(e.target.value as 'simulated_chain' | 'live_gateway')
                }
                className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              >
                <option value="simulated_chain">Simulated Service-Chain DAG</option>
                <option value="live_gateway">Live Kind E-Commerce Gateway</option>
              </select>
            </div>

            <label className="flex items-center gap-2 text-muted-foreground">
              <input
                type="checkbox"
                checked={testSpoof}
                onChange={(e) => setTestSpoof(e.target.checked)}
              />
              Inject spoofed client priority claim (100 / checkout) to verify guardrail
            </label>

            <Button
              type="button"
              onClick={() =>
                submitRequest.mutate({
                  route_path: routePath,
                  execution_mode: execMode,
                  claimed_priority: testSpoof ? 100 : null,
                  claimed_class: testSpoof ? 'checkout' : null,
                })
              }
              disabled={submitRequest.isPending}
              className="w-full"
            >
              {submitRequest.isPending ? 'Scheduling Request...' : 'Submit Scheduled Request'}
            </Button>

            <div className="mt-3 rounded border border-border bg-muted/20 p-2.5">
              <div className="mb-1.5 flex items-center justify-between text-muted-foreground">
                <span>Recent Requests ({data.recent_requests.length})</span>
                <span>Click to inspect trace</span>
              </div>
              <div className="max-h-44 space-y-1 overflow-y-auto">
                {data.recent_requests.slice(0, 8).map((req) => (
                  <button
                    key={req.id}
                    type="button"
                    onClick={() => setSelectedReqId(req.id)}
                    className={`flex w-full items-center justify-between rounded px-2 py-1 text-left transition ${
                      selectedRequest?.id === req.id
                        ? 'bg-primary/20 text-foreground'
                        : 'text-muted-foreground hover:bg-muted/40'
                    }`}
                  >
                    <span className="font-mono text-[11px]">
                      {req.id.slice(0, 10)} · {req.request_class}
                    </span>
                    <span className="flex items-center gap-1.5">
                      {req.spoofing_detected && (
                        <Badge variant="synthetic">Spoof Blocked</Badge>
                      )}
                      <span className="font-mono text-[11px]">
                        {req.end_to_end_ms.toFixed(1)} ms
                      </span>
                    </span>
                  </button>
                ))}
                {data.recent_requests.length === 0 && (
                  <p className="text-muted-foreground">No requests submitted yet.</p>
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Request Lifecycle &amp; Service-Chain Trace Explorer</CardTitle>
              <CardDescription>
                Per-hop DAG execution including parallel payment || shipping settlement
              </CardDescription>
            </div>
            <GitBranch className="h-4 w-4 text-cyan-400" />
          </CardHeader>
          <CardContent>
            {selectedRequest ? (
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-muted/20 p-2.5">
                  <div>
                    <span className="font-mono text-foreground">{selectedRequest.id}</span>
                    <span className="ml-2 text-muted-foreground">
                      class={selectedRequest.request_class} · prio={selectedRequest.priority} ·
                      policy={selectedRequest.policy_used}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <ProvenanceBadge provenance={selectedRequest.provenance} />
                    {selectedRequest.sla_met ? (
                      <span className="inline-flex items-center gap-1 text-emerald-400">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        SLA Met ({selectedRequest.end_to_end_ms.toFixed(1)} /{' '}
                        {selectedRequest.target_sla_ms} ms)
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-rose-400">
                        <AlertTriangle className="h-3.5 w-3.5" />
                        SLA Missed ({selectedRequest.end_to_end_ms.toFixed(1)} ms)
                      </span>
                    )}
                  </div>
                </div>

                {selectedRequest.spoofing_detected && (
                  <div className="rounded border border-amber-800/70 bg-amber-950/40 px-3 py-2 text-amber-200">
                    Client priority spoofing attempt detected and ignored. Server enforced
                    priority={selectedRequest.priority} for {selectedRequest.route_path}.
                  </div>
                )}

                <div className="grid grid-cols-3 gap-2">
                  <div className="rounded border border-border bg-muted/20 p-2">
                    <div className="text-muted-foreground">Queue Wait</div>
                    <div className="font-mono text-sm text-foreground">
                      {selectedRequest.queue_wait_ms.toFixed(2)} ms
                    </div>
                  </div>
                  <div className="rounded border border-border bg-muted/20 p-2">
                    <div className="text-muted-foreground">Service Exec</div>
                    <div className="font-mono text-sm text-foreground">
                      {selectedRequest.service_exec_ms.toFixed(2)} ms
                    </div>
                  </div>
                  <div className="rounded border border-border bg-muted/20 p-2">
                    <div className="text-muted-foreground">End-to-End</div>
                    <div className="font-mono text-sm text-cyan-300">
                      {selectedRequest.end_to_end_ms.toFixed(2)} ms
                    </div>
                  </div>
                </div>

                <div className="space-y-1.5">
                  {selectedRequest.trace.map((span, idx) => (
                    <div
                      key={`${span.service}-${idx}`}
                      className="flex items-center justify-between rounded border border-border/80 bg-muted/10 px-2.5 py-1.5"
                    >
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px]">
                          {span.stage}
                        </span>
                        <span className="font-medium text-foreground">{span.service}</span>
                        {span.parallel_group && (
                          <Badge variant="actual">parallel: {span.parallel_group}</Badge>
                        )}
                      </div>
                      <span className="font-mono text-muted-foreground">
                        {span.duration_ms.toFixed(2)} ms ({span.status})
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                Submit a request on the left to inspect its scheduling decision and service-chain
                spans.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* F. Policy Comparison & G. Fairness Analysis */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>Policy Benchmark &amp; Fairness Analysis</CardTitle>
            <CardDescription>
              Seeded comparison of FIFO, Strict Priority, WFQ, EDF, and Adaptive Priority
            </CardDescription>
          </div>
          <Scale className="h-4 w-4 text-cyan-400" />
        </CardHeader>
        <CardContent>
          <div className="mb-4 flex flex-wrap items-end gap-3 text-xs">
            <div>
              <label htmlFor="exp-scenario" className="mb-1 block text-muted-foreground">
                Scenario
              </label>
              <select
                id="exp-scenario"
                value={expScenario}
                onChange={(e) => setExpScenario(e.target.value as OptScenario)}
                className="rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              >
                {SCENARIO_OPTIONS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="exp-count" className="mb-1 block text-muted-foreground">
                Requests
              </label>
              <input
                id="exp-count"
                type="number"
                min={10}
                max={300}
                value={expCount}
                onChange={(e) => setExpCount(Number(e.target.value) || 80)}
                className="w-24 rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              />
            </div>
            <div>
              <label htmlFor="exp-conc" className="mb-1 block text-muted-foreground">
                Concurrency
              </label>
              <input
                id="exp-conc"
                type="number"
                min={1}
                max={32}
                value={expConcurrency}
                onChange={(e) => setExpConcurrency(Number(e.target.value) || 10)}
                className="w-24 rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              />
            </div>
            <div>
              <label htmlFor="exp-seed" className="mb-1 block text-muted-foreground">
                Seed
              </label>
              <input
                id="exp-seed"
                type="number"
                value={expSeed}
                onChange={(e) => setExpSeed(Number(e.target.value) || 42)}
                className="w-24 rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              />
            </div>
            <Button
              type="button"
              onClick={() =>
                runExperiment.mutate({
                  scenario: expScenario,
                  request_count: expCount,
                  concurrency: expConcurrency,
                  seed: expSeed,
                  repeat_seeds: 2,
                })
              }
              disabled={runExperiment.isPending}
            >
              {runExperiment.isPending ? 'Running 5-Policy Benchmark...' : 'Run 5-Policy Benchmark'}
            </Button>
          </div>

          {comparisonChartData.length > 0 ? (
            <div className="space-y-5">
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={comparisonChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="policy" stroke="#94a3b8" fontSize={11} />
                    <YAxis stroke="#94a3b8" fontSize={11} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        borderColor: '#334155',
                        fontSize: '12px',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Bar
                      dataKey="checkout_pct"
                      name="Checkout Success %"
                      fill="#10b981"
                      isAnimationActive={false}
                    />
                    <Bar
                      dataKey="fairness_pct"
                      name="Jain's Fairness %"
                      fill="#06b6d4"
                      isAnimationActive={false}
                    />
                    <Bar
                      dataKey="p95_ms"
                      name="P95 Latency (ms)"
                      fill="#f59e0b"
                      isAnimationActive={false}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-3">Policy</th>
                      <th className="py-2 pr-3">Mean / P95 ms</th>
                      <th className="py-2 pr-3">Checkout Success</th>
                      <th className="py-2 pr-3">Bg Completion</th>
                      <th className="py-2 pr-3">Starvation Incidents</th>
                      <th className="py-2 pr-3">Jain&apos;s Fairness</th>
                      <th className="py-2">Overhead ms</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {data.latest_comparison.map((m) => (
                      <tr key={`${m.experiment_id}-${m.policy}`}>
                        <td className="py-2 pr-3 font-medium">{m.policy}</td>
                        <td className="py-2 pr-3 font-mono">
                          {m.mean_latency_ms.toFixed(1)} / {m.p95_latency_ms.toFixed(1)}
                        </td>
                        <td className="py-2 pr-3 text-emerald-400">
                          {(m.checkout_success_rate * 100).toFixed(1)}%
                        </td>
                        <td className="py-2 pr-3">
                          {(m.background_completion_rate * 100).toFixed(1)}%
                        </td>
                        <td className="py-2 pr-3 text-amber-400">{m.starvation_incidents}</td>
                        <td className="py-2 pr-3 font-mono text-cyan-300">
                          {m.jains_fairness_index.toFixed(4)}
                        </td>
                        <td className="py-2 font-mono">{m.scheduling_overhead_ms.toFixed(3)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              No benchmark runs persisted yet. Click &quot;Run 5-Policy Benchmark&quot; to compare
              all five scheduling strategies under identical seeded workloads.
            </p>
          )}
        </CardContent>
      </Card>

      {/* H. Experiment History */}
      <Card>
        <CardHeader>
          <CardTitle>Scheduling Experiment History</CardTitle>
          <CardDescription>Persisted seeded multi-policy runs with provenance labels</CardDescription>
        </CardHeader>
        <CardContent>
          {data.experiments.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-3">Experiment ID</th>
                    <th className="py-2 pr-3">Scenario</th>
                    <th className="py-2 pr-3">Requests x Concurrency</th>
                    <th className="py-2 pr-3">Seed (Repeats)</th>
                    <th className="py-2 pr-3">Provenance</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {data.experiments.map((exp) => (
                    <tr key={exp.id}>
                      <td className="py-2 pr-3 font-mono">{exp.id}</td>
                      <td className="py-2 pr-3">{exp.scenario}</td>
                      <td className="py-2 pr-3">
                        {exp.request_count} x {exp.concurrency}
                      </td>
                      <td className="py-2 pr-3 font-mono">
                        {exp.seed} ({exp.repeat_seeds}x)
                      </td>
                      <td className="py-2 pr-3">
                        <ProvenanceBadge provenance={exp.provenance} />
                      </td>
                      <td className="py-2">{exp.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">No scheduling experiments recorded yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
