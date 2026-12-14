import { useEffect, useMemo, useState } from 'react'
import {
  Activity,
  CheckCircle2,
  Download,
  FlaskConical,
  GitMerge,
  Play,
  RefreshCw,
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
  useOrchestrationOverviewQuery,
  useRunOrchestrationCycleMutation,
  useRunOrchestrationExperimentMutation,
  useUpdateOrchestrationPolicyMutation,
} from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge, ProvenanceBadge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorState, LoadingState } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'
import type { ControlModeLiteral, OptScenario, OrchestrationPolicyConfig } from '@/types/api'

const SCENARIOS: Array<{ value: OptScenario; label: string }> = [
  { value: 'steady', label: 'Steady' },
  { value: 'flash_sale', label: 'Flash Sale' },
  { value: 'noisy_neighbour', label: 'Noisy Neighbour' },
  { value: 'high_priority_burst', label: 'High Priority Burst' },
  { value: 'gradual_drift', label: 'Gradual Drift' },
]

export function OrchestrationPage() {
  const { data, isLoading, error, refetch } = useOrchestrationOverviewQuery()
  const updatePolicy = useUpdateOrchestrationPolicyMutation()
  const runCycle = useRunOrchestrationCycleMutation()
  const runExperiment = useRunOrchestrationExperimentMutation()

  const [policyDraft, setPolicyDraft] = useState<OrchestrationPolicyConfig | null>(null)
  const [bearerToken, setBearerToken] = useState('')
  const [scenario, setScenario] = useState<OptScenario>('flash_sale')
  const [triggerType, setTriggerType] = useState('manual')
  const [expCount, setExpCount] = useState(120)
  const [expConc, setExpConc] = useState(16)
  const [expSeed, setExpSeed] = useState(42)
  const [selectedCycleId, setSelectedCycleId] = useState<string | null>(null)

  useEffect(() => {
    if (data?.policy && !policyDraft) {
      setPolicyDraft(data.policy)
    }
  }, [data?.policy, policyDraft])

  const selectedCycle = useMemo(() => {
    if (!data?.cycles?.length) return null
    if (selectedCycleId) {
      return data.cycles.find((c) => c.id === selectedCycleId) ?? data.cycles[0]
    }
    return data.cycles[0]
  }, [data?.cycles, selectedCycleId])

  const chartData = useMemo(() => {
    if (!data?.latest_comparison?.length) return []
    return data.latest_comparison.map((m) => ({
      strategy: m.strategy.replace(/_/g, ' '),
      checkout_pct: Number((m.checkout_success_mean * 100).toFixed(1)),
      fairness_pct: Number((m.jains_fairness_mean * 100).toFixed(1)),
      p95_ms: Number(m.p95_latency_mean_ms.toFixed(1)),
    }))
  }, [data?.latest_comparison])

  if (isLoading && !data) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Adaptive Orchestration & Evaluation"
          description="15-stage closed-loop scheduling orchestration and 4-strategy statistical evaluation."
        />
        <LoadingState label="Loading Adaptive Orchestration Center..." />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Adaptive Orchestration & Evaluation"
          description="15-stage closed-loop scheduling orchestration and 4-strategy statistical evaluation."
        />
        <ErrorState
          message={error instanceof Error ? error.message : 'Unable to reach orchestration API.'}
          onRetry={() => void refetch()}
        />
      </div>
    )
  }

  const activePolicy = policyDraft ?? data.policy

  return (
    <div className="space-y-6">
      <PageHeader
        title="Adaptive Orchestration & Evaluation"
        description="Coordinated 15-stage closed-loop control across monitoring, forecasting, interference, optimization, request scheduling & human-approved Kubernetes execution."
        provenance={data.provenance}
        actions={
          <Badge variant={data.policy.control_mode === 'observe_only' ? 'synthetic' : 'actual'}>
            Mode: {data.policy.control_mode}
          </Badge>
        }
      />

      {/* Overview KPIs */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Control Mode"
          value={data.policy.control_mode}
          subtext={`Cooldown: ${data.policy.cooldown_sec}s · Hysteresis: ${data.policy.hysteresis_latency_delta_ms}ms`}
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <MetricCard
          label="Active Cycles"
          value={String(data.active_cycles)}
          subtext={`Max concurrent: ${data.policy.max_concurrent_cycles}`}
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="Completed Cycles"
          value={String(data.completed_cycles)}
          subtext={`Recovered interrupted: ${data.interrupted_recovered}`}
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="good"
        />
        <MetricCard
          label="Benchmark Runs"
          value={String(data.experiments.length)}
          subtext="4-strategy x 5-scenario seeded"
          icon={<FlaskConical className="h-4 w-4" />}
        />
      </div>

      {/* Control Mode Policy + Trigger Cycle */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Orchestration Policy &amp; Triggers</CardTitle>
              <CardDescription>
                Default observe_only; mode changes require verified operator/admin JWT
              </CardDescription>
            </div>
            <Sliders className="h-4 w-4 text-cyan-400" />
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div>
              <label htmlFor="orch-mode" className="mb-1 block text-muted-foreground">
                Control Mode
              </label>
              <select
                id="orch-mode"
                value={activePolicy.control_mode}
                onChange={(e) =>
                  setPolicyDraft({
                    ...activePolicy,
                    control_mode: e.target.value as ControlModeLiteral,
                  })
                }
                className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              >
                <option value="observe_only">Observe-Only (Default)</option>
                <option value="recommendation_only">Recommendation-Only</option>
                <option value="human_approved_execution">Human-Approved Execution</option>
              </select>
            </div>

            <div>
              <label htmlFor="orch-jwt" className="mb-1 block text-muted-foreground">
                Operator / Admin Bearer JWT (for policy updates)
              </label>
              <input
                id="orch-jwt"
                type="password"
                value={bearerToken}
                onChange={(e) => setBearerToken(e.target.value)}
                placeholder="Paste HS256 JWT"
                className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              />
            </div>

            <Button
              type="button"
              variant="secondary"
              onClick={() => updatePolicy.mutate({ payload: activePolicy, bearerToken })}
              disabled={updatePolicy.isPending}
              className="w-full"
            >
              {updatePolicy.isPending ? 'Saving Mode...' : 'Save Control Mode & Stability Policy'}
            </Button>

            <div className="border-t border-border pt-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="orch-scen" className="mb-1 block text-muted-foreground">
                    Scenario
                  </label>
                  <select
                    id="orch-scen"
                    value={scenario}
                    onChange={(e) => setScenario(e.target.value as OptScenario)}
                    className="w-full rounded border border-border bg-background px-2 py-1.5 text-foreground"
                  >
                    {SCENARIOS.map((s) => (
                      <option key={s.value} value={s.value}>
                        {s.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="orch-trig" className="mb-1 block text-muted-foreground">
                    Trigger Type
                  </label>
                  <select
                    id="orch-trig"
                    value={triggerType}
                    onChange={(e) => setTriggerType(e.target.value)}
                    className="w-full rounded border border-border bg-background px-2 py-1.5 text-foreground"
                  >
                    <option value="manual">Manual</option>
                    <option value="periodic">Periodic</option>
                    <option value="workload">Workload-Triggered</option>
                    <option value="threshold">Threshold-Triggered</option>
                    <option value="forecast">Forecast-Triggered</option>
                  </select>
                </div>
              </div>
              <Button
                type="button"
                onClick={() =>
                  runCycle.mutate({
                    scenario,
                    trigger_type: triggerType,
                    bypass_cooldown: true,
                  })
                }
                disabled={runCycle.isPending}
                className="mt-3 w-full"
              >
                <Play className="mr-1.5 h-3.5 w-3.5" />
                {runCycle.isPending ? 'Running Control Cycle...' : 'Trigger Closed-Loop Cycle'}
              </Button>
            </div>
          </CardContent>
        </Card>

        {/* 15-Stage Control-Cycle Timeline */}
        <Card className="lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>15-Stage Control-Cycle Timeline</CardTitle>
              <CardDescription>
                Persisted stage status, timestamps &amp; evidence references
              </CardDescription>
            </div>
            <GitMerge className="h-4 w-4 text-cyan-400" />
          </CardHeader>
          <CardContent>
            {selectedCycle ? (
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-muted/20 p-2.5">
                  <div>
                    <span className="font-mono font-medium">{selectedCycle.id}</span>
                    <span className="ml-2 text-muted-foreground">
                      {selectedCycle.scenario} · {selectedCycle.trigger_type} ·{' '}
                      {selectedCycle.control_mode}
                    </span>
                  </div>
                  <Badge
                    variant={
                      selectedCycle.status.startsWith('completed') ? 'actual' : 'synthetic'
                    }
                  >
                    {selectedCycle.status}
                  </Badge>
                </div>
                <p className="text-muted-foreground">{selectedCycle.summary}</p>
                <div className="max-h-64 space-y-1 overflow-y-auto">
                  {selectedCycle.stages.map((st) => (
                    <div
                      key={st.stage_order}
                      className="flex items-center justify-between rounded border border-border/70 bg-muted/10 px-2.5 py-1"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[10px] text-muted-foreground">
                          #{st.stage_order}
                        </span>
                        <span className="font-medium">{st.stage_name}</span>
                        <span className="text-muted-foreground">{st.detail}</span>
                      </div>
                      <Badge variant={st.status === 'completed' ? 'actual' : 'unavailable'}>
                        {st.status}
                      </Badge>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                Trigger a closed-loop cycle to inspect its 15-stage execution timeline.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* 4-Strategy Experimental Validation */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>4-Strategy Comparative Evaluation</CardTitle>
            <CardDescription>
              Default K8s vs Fixed Priority vs Optimization (No Agent) vs Full Adaptive Orchestration
            </CardDescription>
          </div>
          <a
            href="/api/v1/orchestration/experiments/export.csv"
            className="inline-flex items-center gap-1.5 rounded border border-border px-2.5 py-1 text-xs hover:bg-muted"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </a>
        </CardHeader>
        <CardContent>
          <div className="mb-4 flex flex-wrap items-end gap-3 text-xs">
            <div>
              <label htmlFor="p11-scen" className="mb-1 block text-muted-foreground">
                Scenario
              </label>
              <select
                id="p11-scen"
                value={scenario}
                onChange={(e) => setScenario(e.target.value as OptScenario)}
                className="rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              >
                {SCENARIOS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="p11-req" className="mb-1 block text-muted-foreground">
                Requests
              </label>
              <input
                id="p11-req"
                type="number"
                value={expCount}
                onChange={(e) => setExpCount(Number(e.target.value) || 120)}
                className="w-24 rounded border border-border bg-background px-2.5 py-1.5"
              />
            </div>
            <div>
              <label htmlFor="p11-conc" className="mb-1 block text-muted-foreground">
                Concurrency
              </label>
              <input
                id="p11-conc"
                type="number"
                value={expConc}
                onChange={(e) => setExpConc(Number(e.target.value) || 16)}
                className="w-24 rounded border border-border bg-background px-2.5 py-1.5"
              />
            </div>
            <div>
              <label htmlFor="p11-seed" className="mb-1 block text-muted-foreground">
                Seed
              </label>
              <input
                id="p11-seed"
                type="number"
                value={expSeed}
                onChange={(e) => setExpSeed(Number(e.target.value) || 42)}
                className="w-24 rounded border border-border bg-background px-2.5 py-1.5"
              />
            </div>
            <Button
              type="button"
              onClick={() =>
                runExperiment.mutate({
                  scenario,
                  request_count: expCount,
                  concurrency: expConc,
                  seed: expSeed,
                  repeat_seeds: 3,
                })
              }
              disabled={runExperiment.isPending}
            >
              <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
              {runExperiment.isPending ? 'Running 4-Strategy Benchmark...' : 'Run 4-Strategy Benchmark'}
            </Button>
          </div>

          {chartData.length > 0 ? (
            <div className="space-y-4">
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="strategy" stroke="#94a3b8" fontSize={11} />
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
                      <th className="py-2 pr-3">Strategy</th>
                      <th className="py-2 pr-3">Checkout Success (Mean±Std)</th>
                      <th className="py-2 pr-3">P95 Latency (ms)</th>
                      <th className="py-2 pr-3">Jain&apos;s Fairness</th>
                      <th className="py-2 pr-3">Starvation</th>
                      <th className="py-2 pr-3">Completion (Comp/Drop/Exp)</th>
                      <th className="py-2 pr-3">Action Churn Proxy</th>
                      <th className="py-2">Scaling / Osc / Rollbacks</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {data.latest_comparison.map((m) => (
                      <tr key={`${m.experiment_id}-${m.strategy}`}>
                        <td className="py-2 pr-3 font-medium">{m.strategy}</td>
                        <td className="py-2 pr-3 font-mono text-emerald-400">
                          {(m.checkout_success_mean * 100).toFixed(1)}% ±{' '}
                          {(m.checkout_success_std * 100).toFixed(1)}%
                        </td>
                        <td className="py-2 pr-3 font-mono">
                          {m.p95_latency_mean_ms.toFixed(1)} ± {m.p95_latency_std_ms.toFixed(1)}
                        </td>
                        <td className="py-2 pr-3 font-mono text-cyan-300">
                          {m.jains_fairness_mean.toFixed(4)}
                        </td>
                        <td className="py-2 pr-3">{m.starvation_incidents_mean.toFixed(1)}</td>
                        <td className="py-2 pr-3 font-mono text-muted-foreground">
                          {(m.completed_count_mean ?? 0).toFixed(0)}/
                          {(m.dropped_count_mean ?? 0).toFixed(0)}/
                          {(m.expired_count_mean ?? 0).toFixed(0)}
                        </td>
                        <td className="py-2 pr-3 font-mono">{m.stability_score.toFixed(2)}</td>
                        <td className="py-2 font-mono">
                          {m.scaling_actions_count.toFixed(1)} /{' '}
                          {(m.oscillation_events_count ?? 0).toFixed(1)} /{' '}
                          {m.rollback_count.toFixed(1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              Click &quot;Run 4-Strategy Benchmark&quot; to compare all 4 strategies across repeated
              seeded runs.
            </p>
          )}
        </CardContent>
      </Card>

      {/* Control-Cycle History */}
      <Card>
        <CardHeader>
          <CardTitle>Control-Cycle History</CardTitle>
          <CardDescription>Click any cycle to inspect its 15-stage timeline</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-3">Cycle ID</th>
                  <th className="py-2 pr-3">Scenario / Trigger</th>
                  <th className="py-2 pr-3">Mode</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Summary</th>
                  <th className="py-2">Started</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/70">
                {data.cycles.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => setSelectedCycleId(c.id)}
                    className="cursor-pointer hover:bg-muted/30"
                  >
                    <td className="py-2 pr-3 font-mono">{c.id}</td>
                    <td className="py-2 pr-3">
                      {c.scenario} ({c.trigger_type})
                    </td>
                    <td className="py-2 pr-3">{c.control_mode}</td>
                    <td className="py-2 pr-3">
                      <ProvenanceBadge provenance={data.provenance} />
                    </td>
                    <td className="py-2 pr-3 text-muted-foreground">{c.summary}</td>
                    <td className="py-2 font-mono">{formatTimestamp(c.started_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
