import { useState, type FormEvent } from 'react'
import { Activity, AlertTriangle, CheckCircle2, Play, Server, Timer } from 'lucide-react'
import {
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useOptimizationOverviewQuery, useRunOptimizationMutation } from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState, SuccessBanner } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'
import type {
  ObjectiveValuesOut,
  OptAlgorithm,
  OptScenario,
  OptSource,
  OptimizationSolutionOut,
} from '@/types/api'

type ObjectiveKey = keyof ObjectiveValuesOut

const OBJECTIVE_LABELS: { key: ObjectiveKey; label: string }[] = [
  { key: 'j_sla', label: 'J_SLA (Latency/SLA)' },
  { key: 'j_intf', label: 'J_intf (Interference)' },
  { key: 'j_bal', label: 'J_bal (Imbalance)' },
  { key: 'j_cost', label: 'J_cost (Resource Cost)' },
  { key: 'j_mig', label: 'J_mig (Migrations)' },
]

export function OptimizationPage() {
  const [scenario, setScenario] = useState<OptScenario>('flash_sale')
  const [source, setSource] = useState<OptSource>('auto')
  const [algorithm, setAlgorithm] = useState<OptAlgorithm>('compare_all')
  const [popSize, setPopSize] = useState(32)
  const [generations, setGenerations] = useState(25)
  const [seed, setSeed] = useState(42)
  const [headroomPct, setHeadroomPct] = useState(10)
  const [xAxisObj, setXAxisObj] = useState<ObjectiveKey>('j_sla')
  const [yAxisObj, setYAxisObj] = useState<ObjectiveKey>('j_intf')
  const [inspectedKey, setInspectedKey] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const overviewQuery = useOptimizationOverviewQuery()
  const runMutation = useRunOptimizationMutation()

  if (overviewQuery.isLoading) {
    return <LoadingState label="Loading Mathematical Optimization Engine and readiness state..." />
  }
  if (overviewQuery.isError) {
    return (
      <ErrorState
        message={(overviewQuery.error as Error).message}
        onRetry={() => void overviewQuery.refetch()}
      />
    )
  }

  const overview = overviewQuery.data!
  const { readiness } = overview
  const latestRun = runMutation.data ?? overview.latest_run

  const activeSolution: OptimizationSolutionOut | null = latestRun
    ? (latestRun.pareto_solutions.find((s) => s.solution_key === inspectedKey) ??
      latestRun.selected_recommendation ??
      latestRun.pareto_solutions[0] ??
      null)
    : null

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    setNotice(null)
    setInspectedKey(null)
    runMutation.mutate(
      {
        scenario,
        source,
        algorithm,
        population_size: popSize,
        generations,
        seed,
        repeat_seeds: 1,
        headroom_fraction: headroomPct / 100,
        migration_budget: null,
      },
      {
        onSuccess: (res) => {
          setNotice(
            res.feasible
              ? `Optimization ${res.id} completed (${res.pareto_count} Pareto solutions in ${res.runtime_ms}ms). Proposal only.`
              : `Optimization ${res.id} diagnosed infeasible: constraints cannot be satisfied under current inputs.`,
          )
        },
      },
    )
  }

  const scatterData = (latestRun?.pareto_solutions ?? []).map((sol) => ({
    x: sol.objectives[xAxisObj],
    y: sol.objectives[yAxisObj],
    key: sol.solution_key,
    isSelected: sol.is_selected,
    checkoutMs: sol.checkout_latency_ms,
    replicas: sol.total_replicas,
    migrations: sol.total_migrations,
  }))

  return (
    <div className="space-y-6">
      <PageHeader
        title="Mathematical Optimization Engine"
        description="Multi-objective service placement and replica sizing (pymoo NSGA-II, HiGHS MILP reference, Greedy baseline). Proposal-only — no autonomous cluster mutation."
        provenance={latestRun?.data_provenance ?? readiness.data_provenance}
        actions={
          <Badge variant={readiness.kubernetes_reachable ? 'actual' : 'unavailable'}>
            {readiness.kubernetes_reachable
              ? `K8s Workers: ${readiness.worker_nodes_available}`
              : 'K8s Unreachable'}
          </Badge>
        }
      />

      {notice && <SuccessBanner message={notice} />}
      {runMutation.isError && <ErrorState message={(runMutation.error as Error).message} />}

      {/* A. Optimization Overview */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Schedulable Workers"
          value={`${readiness.worker_nodes_available} nodes`}
          subtext={`${readiness.services_count} services | Intf ${readiness.interference_measured_cells}/${readiness.interference_total_cells} cells`}
          icon={<Server className="h-4 w-4" />}
        />
        <MetricCard
          label="Feasibility Status"
          value={latestRun ? (latestRun.feasible ? 'Feasible' : 'Infeasible') : 'Ready'}
          subtext={latestRun ? `${latestRun.pareto_count} Pareto solutions` : 'Awaiting run'}
          tone={latestRun ? (latestRun.feasible ? 'good' : 'bad') : 'default'}
          icon={
            latestRun?.feasible === false ? (
              <AlertTriangle className="h-4 w-4 text-rose-400" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )
          }
        />
        <MetricCard
          label="Predicted Checkout SLA"
          value={activeSolution ? `${activeSolution.checkout_latency_ms} ms` : 'Unavailable'}
          subtext={
            activeSolution
              ? `SLA viol ${(activeSolution.sla_violation_rate * 100).toFixed(1)}% | Reps ${activeSolution.total_replicas}`
              : 'Target SLA <= 600ms'
          }
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="Last Solver Runtime"
          value={latestRun ? `${latestRun.runtime_ms} ms` : '—'}
          subtext={latestRun ? `Alg: ${latestRun.algorithm} | Seed ${latestRun.seed}` : 'pymoo + HiGHS MILP'}
          icon={<Timer className="h-4 w-4" />}
        />
      </div>

      {/* B. Configuration Form */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Configure Multi-Objective Optimization Run</CardTitle>
          <CardDescription>
            {readiness.ortools_note} Outputs validated scheduling proposals only.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-4 md:grid-cols-7">
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Scenario</span>
              <select
                value={scenario}
                onChange={(e) => setScenario(e.target.value as OptScenario)}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              >
                <option value="flash_sale">Flash Sale</option>
                <option value="steady">Steady Baseline</option>
                <option value="noisy_neighbour">Noisy Neighbour</option>
                <option value="high_priority_burst">High Priority Burst</option>
                <option value="gradual_drift">Gradual Drift</option>
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Input Source</span>
              <select
                value={source}
                onChange={(e) => setSource(e.target.value as OptSource)}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              >
                <option value="auto">Auto (Live K8s if UP)</option>
                <option value="actual_cluster">Actual Cluster</option>
                <option value="synthetic_experiment">Synthetic Topology</option>
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Algorithm</span>
              <select
                value={algorithm}
                onChange={(e) => setAlgorithm(e.target.value as OptAlgorithm)}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              >
                <option value="compare_all">Compare All (NSGA-II + MILP + Greedy)</option>
                <option value="nsga2">pymoo NSGA-II</option>
                <option value="milp">HiGHS MILP Reference</option>
                <option value="greedy">Greedy Heuristic</option>
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Pop / Gens</span>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  min={12}
                  max={200}
                  value={popSize}
                  onChange={(e) => setPopSize(Number(e.target.value))}
                  className="w-1/2 rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                />
                <input
                  type="number"
                  min={5}
                  max={150}
                  value={generations}
                  onChange={(e) => setGenerations(Number(e.target.value))}
                  className="w-1/2 rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                />
              </div>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Headroom %</span>
              <input
                type="number"
                min={0}
                max={45}
                value={headroomPct}
                onChange={(e) => setHeadroomPct(Number(e.target.value))}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              />
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Random Seed</span>
              <input
                type="number"
                min={0}
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              />
            </label>
            <div className="flex items-end">
              <Button type="submit" disabled={runMutation.isPending} className="w-full gap-2">
                <Play className="h-4 w-4" />
                {runMutation.isPending ? 'Solving...' : 'Run Optimizer'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {latestRun && !latestRun.feasible && (
        <Card className="border-rose-500/40 bg-rose-500/10">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base text-rose-300">
              <AlertTriangle className="h-4 w-4" />
              Optimization Infeasible — Hard Constraints Violated
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="list-disc space-y-1 pl-5 text-xs text-rose-200">
              {latestRun.infeasibility_reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {!latestRun ? (
        <EmptyState
          title="No optimization runs yet"
          description="Configure a scenario and click Run Optimizer to compute feasible multi-objective placements."
        />
      ) : (
        <>
          {/* C. Pareto Front + E. Recommendation Rationale */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle className="text-base">Pareto Trade-off Frontier</CardTitle>
                    <CardDescription>
                      Feasible non-dominated solutions. Cyan = Selected Compromise; Click point to inspect.
                    </CardDescription>
                  </div>
                  <div className="flex gap-2">
                    <select
                      aria-label="Pareto X Axis"
                      value={xAxisObj}
                      onChange={(e) => setXAxisObj(e.target.value as ObjectiveKey)}
                      className="rounded border border-border bg-background px-2 py-1 text-xs"
                    >
                      {OBJECTIVE_LABELS.map((o) => (
                        <option key={o.key} value={o.key}>
                          X: {o.label}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Pareto Y Axis"
                      value={yAxisObj}
                      onChange={(e) => setYAxisObj(e.target.value as ObjectiveKey)}
                      className="rounded border border-border bg-background px-2 py-1 text-xs"
                    >
                      {OBJECTIVE_LABELS.map((o) => (
                        <option key={o.key} value={o.key}>
                          Y: {o.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {scatterData.length === 0 ? (
                  <EmptyState
                    title="No Pareto solutions"
                    description="Adjust headroom or scenario constraints."
                  />
                ) : (
                  <div className="h-72 w-full">
                    <ResponsiveContainer width="100%" height={272} minWidth={0}>
                      <ScatterChart>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                        <XAxis
                          type="number"
                          dataKey="x"
                          name={xAxisObj}
                          tick={{ fontSize: 11, fill: '#94a3b8' }}
                        />
                        <YAxis
                          type="number"
                          dataKey="y"
                          name={yAxisObj}
                          tick={{ fontSize: 11, fill: '#94a3b8' }}
                        />
                        <Tooltip
                          cursor={{ strokeDasharray: '3 3' }}
                          contentStyle={{
                            backgroundColor: '#0f131a',
                            borderColor: '#1f2735',
                            borderRadius: '8px',
                            fontSize: '12px',
                          }}
                        />
                        <Scatter
                          name="Pareto Solutions"
                          data={scatterData}
                          isAnimationActive={false}
                          onClick={(pt) => {
                            if (pt?.key) setInspectedKey(String(pt.key))
                          }}
                        >
                          {scatterData.map((entry) => (
                            <Cell
                              key={entry.key}
                              fill={
                                entry.key === activeSolution?.solution_key
                                  ? '#38bdf8'
                                  : entry.isSelected
                                    ? '#10b981'
                                    : '#f59e0b'
                              }
                            />
                          ))}
                        </Scatter>
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <CardTitle className="text-base">
                      {activeSolution?.is_selected
                        ? 'Selected Recommendation'
                        : `Inspecting Pareto Candidate (${activeSolution?.solution_key ?? 'None'})`}
                    </CardTitle>
                    <CardDescription>
                      Explicit objective breakdown, hard constraints, and uncertainty notes.
                    </CardDescription>
                  </div>
                  {activeSolution && (
                    <Badge variant={activeSolution.feasible ? 'actual' : 'danger'}>
                      {activeSolution.feasible ? 'Constraints Satisfied' : 'Violations'}
                    </Badge>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {!activeSolution ? (
                  <EmptyState title="No valid solution" description="Run a feasible configuration." />
                ) : (
                  <>
                    <div className="grid grid-cols-5 gap-2 text-center">
                      {OBJECTIVE_LABELS.map((o) => (
                        <div
                          key={o.key}
                          className="rounded-lg border border-border bg-muted/20 p-2"
                        >
                          <div className="text-[10px] text-muted-foreground">{o.key}</div>
                          <div className="font-mono text-sm font-semibold">
                            {activeSolution.objectives[o.key].toFixed(3)}
                          </div>
                        </div>
                      ))}
                    </div>
                    <p className="rounded-lg border border-border bg-muted/15 p-3 text-xs text-muted-foreground">
                      {latestRun.selected_recommendation?.selection_rationale ??
                        'Pareto solution evaluated against all hard capacity and DAG SLA constraints.'}
                    </p>
                    <div className="flex flex-wrap gap-2 text-xs">
                      <Badge variant="default">
                        Intf Empirical Coverage: {activeSolution.interference_coverage_pct}%
                      </Badge>
                      <Badge variant="default">
                        Unmeasured Pairs (Est): {activeSolution.unmeasured_pairs_count}
                      </Badge>
                      <Badge variant="default">
                        Total Migrations: {activeSolution.total_migrations}
                      </Badge>
                    </div>
                    {latestRun.pareto_solutions.length > 1 && (
                      <div className="flex flex-wrap gap-1.5">
                        {latestRun.pareto_solutions.slice(0, 8).map((s) => (
                          <Button
                            key={s.solution_key}
                            size="sm"
                            variant={
                              s.solution_key === activeSolution.solution_key ? 'primary' : 'ghost'
                            }
                            onClick={() => setInspectedKey(s.solution_key)}
                            className="text-xs"
                          >
                            {s.solution_key}
                            {s.is_selected ? ' *' : ''}
                          </Button>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </CardContent>
            </Card>
          </div>

          {/* D. Worker Node Capacity & Service Placement */}
          {activeSolution && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Recommended Node Allocations</CardTitle>
                  <CardDescription>
                    Predicted CPU & Memory utilization vs node capacities ({latestRun.headroom_fraction * 100}% headroom enforced).
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {activeSolution.node_allocations.map((na) => (
                    <div
                      key={na.node}
                      className="rounded-lg border border-border bg-muted/15 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-foreground">{na.node}</span>
                        <div className="flex gap-2">
                          <Badge variant={na.schedulable ? 'actual' : 'unavailable'}>
                            {na.schedulable ? 'Worker' : 'Unschedulable'}
                          </Badge>
                          <span className="font-mono text-muted-foreground">
                            CPU {na.cpu_utilization_pct.toFixed(1)}% | Mem {na.memory_utilization_pct.toFixed(1)}%
                          </span>
                        </div>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {Object.entries(na.services).length === 0 ? (
                          <span className="text-muted-foreground">No pods assigned</span>
                        ) : (
                          Object.entries(na.services).map(([svc, cnt]) => (
                            <Badge key={svc} variant="default" className="font-mono text-[10px]">
                              {svc} x{cnt}
                            </Badge>
                          ))
                        )}
                      </div>
                    </div>
                  ))}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Service Replica Changes & Latency</CardTitle>
                  <CardDescription>
                    Current vs recommended replicas under {latestRun.scenario} predicted RPS.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="max-h-72 overflow-y-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border text-muted-foreground">
                          <th className="py-1.5 pr-2">Service</th>
                          <th className="py-1.5 pr-2">Curr</th>
                          <th className="py-1.5 pr-2">Rec</th>
                          <th className="py-1.5 pr-2">Delta</th>
                          <th className="py-1.5 pr-2">RPS</th>
                          <th className="py-1.5">Pred ms</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeSolution.service_allocations.map((sa) => (
                          <tr key={sa.service} className="border-b border-border/40">
                            <td className="py-1.5 pr-2 font-medium">{sa.service}</td>
                            <td className="py-1.5 pr-2 font-mono">{sa.current_replicas}</td>
                            <td className="py-1.5 pr-2 font-mono font-semibold">
                              {sa.recommended_replicas}
                            </td>
                            <td className="py-1.5 pr-2 font-mono">
                              {sa.replica_delta > 0 ? `+${sa.replica_delta}` : sa.replica_delta}
                            </td>
                            <td className="py-1.5 pr-2 font-mono">{sa.predicted_rps}</td>
                            <td className="py-1.5 font-mono">{sa.predicted_latency_ms}ms</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* F. Baseline Comparison + G. Run History */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Scheduling Algorithm Comparison</CardTitle>
                <CardDescription>
                  Identical inputs and hard constraints evaluated across solvers.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="py-2 pr-2">Method</th>
                        <th className="py-2 pr-2">Feas</th>
                        <th className="py-2 pr-2">J_SLA</th>
                        <th className="py-2 pr-2">J_intf</th>
                        <th className="py-2 pr-2">Checkout</th>
                        <th className="py-2 pr-2">Migs</th>
                        <th className="py-2">Time</th>
                      </tr>
                    </thead>
                    <tbody>
                      {latestRun.baseline_comparisons.map((bc) => (
                        <tr key={bc.algorithm} className="border-b border-border/50">
                          <td className="py-2 pr-2 font-mono font-medium">{bc.algorithm}</td>
                          <td className="py-2 pr-2 font-mono">
                            {(bc.feasible_rate * 100).toFixed(0)}%
                          </td>
                          <td className="py-2 pr-2 font-mono">{bc.j_sla_mean.toFixed(3)}</td>
                          <td className="py-2 pr-2 font-mono">{bc.j_intf_mean.toFixed(3)}</td>
                          <td className="py-2 pr-2 font-mono">
                            {bc.checkout_latency_ms_mean.toFixed(1)}ms
                          </td>
                          <td className="py-2 pr-2 font-mono">
                            {bc.total_migrations_mean.toFixed(1)}
                          </td>
                          <td className="py-2 font-mono">{bc.runtime_ms_mean.toFixed(1)}ms</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Optimization History</CardTitle>
                <CardDescription>Persisted runs with seed, feasibility, and provenance.</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="max-h-64 overflow-y-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="py-2 pr-2">Run ID</th>
                        <th className="py-2 pr-2">Scenario</th>
                        <th className="py-2 pr-2">Prov</th>
                        <th className="py-2 pr-2">Status</th>
                        <th className="py-2 pr-2">Pareto</th>
                        <th className="py-2">Time</th>
                      </tr>
                    </thead>
                    <tbody>
                      {overview.history.map((h) => (
                        <tr key={h.id} className="border-b border-border/50">
                          <td className="py-1.5 pr-2 font-mono">{h.id}</td>
                          <td className="py-1.5 pr-2">{h.scenario}</td>
                          <td className="py-1.5 pr-2 font-mono text-[11px]">{h.data_provenance}</td>
                          <td className="py-1.5 pr-2">
                            <Badge variant={h.feasible ? 'actual' : 'danger'} className="text-[10px]">
                              {h.feasible ? 'feasible' : 'infeasible'}
                            </Badge>
                          </td>
                          <td className="py-1.5 pr-2 font-mono">{h.pareto_count}</td>
                          <td className="py-1.5 text-muted-foreground">
                            {formatTimestamp(h.created_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
