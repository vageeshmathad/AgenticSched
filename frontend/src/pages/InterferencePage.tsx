import { useState, type FormEvent } from 'react'
import { Activity, Cpu, Layers, Play, Server, Square } from 'lucide-react'
import {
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
import {
  useInterferenceOverviewQuery,
  useStartInterferenceMutation,
  useStopInterferenceMutation,
} from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState, SuccessBanner } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'
import type { MatrixCellOut, TimeWindow } from '@/types/api'

function cellToneClass(val: number | null | undefined): string {
  if (val === null || val === undefined) {
    return 'border-border bg-muted/20 text-muted-foreground'
  }
  if (val >= 0.4) return 'border-rose-500/40 bg-rose-500/15 text-rose-300'
  if (val >= 0.15) return 'border-amber-500/40 bg-amber-500/15 text-amber-300'
  if (val >= 0.0) return 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
  return 'border-sky-500/30 bg-sky-500/10 text-sky-300'
}

export function InterferencePage() {
  const [windowSel, setWindowSel] = useState<TimeWindow>('5m')
  const [serviceFilter, setServiceFilter] = useState<string>('all')
  const [interfererFilter, setInterfererFilter] = useState<string>('all')
  const [nodeFilter, setNodeFilter] = useState<string>('all')
  const [resourceFilter, setResourceFilter] = useState<string>('all')

  const [expName, setExpName] = useState('Checkout Contention Sweep')
  const [targetNode, setTargetNode] = useState('agenticsched-worker')
  const [repetitions, setRepetitions] = useState(2)
  const [concurrency, setConcurrency] = useState(4)
  const [measureSec, setMeasureSec] = useState(3)
  const [intensity, setIntensity] = useState(2)
  const [lambdaEwma, setLambdaEwma] = useState(0.3)
  const [notice, setNotice] = useState<string | null>(null)

  const query = useInterferenceOverviewQuery(windowSel)
  const startMutation = useStartInterferenceMutation(windowSel)
  const stopMutation = useStopInterferenceMutation(windowSel)

  if (query.isLoading) {
    return <LoadingState label="Loading interference matrix and profiling models..." />
  }

  if (query.isError || !query.data) {
    return (
      <ErrorState
        title="Interference API unavailable"
        message={
          query.error instanceof Error
            ? query.error.message
            : 'Unable to reach /api/v1/interference/overview'
        }
        onRetry={() => void query.refetch()}
      />
    )
  }

  const data = query.data
  const runningExp = data.experiments.find((e) => e.status === 'running') ?? null
  const measuredCells = data.matrix.cells.filter((c) => c.effective_s_ab !== null)

  const maxCheckoutSlowdown = measuredCells
    .filter((c) => c.target_service === 'checkout')
    .reduce<number | null>(
      (acc, c) => (acc === null || (c.effective_s_ab ?? 0) > acc ? c.effective_s_ab : acc),
      null,
    )

  const cellLookup = new Map<string, MatrixCellOut>()
  for (const c of data.matrix.cells) {
    cellLookup.set(`${c.target_service}::${c.interferer}`, c)
  }

  const visibleRows =
    serviceFilter === 'all'
      ? data.matrix.rows
      : data.matrix.rows.filter((r) => r === serviceFilter)
  const visibleCols =
    interfererFilter === 'all'
      ? data.matrix.cols
      : data.matrix.cols.filter((c) => c === interfererFilter)

  const filteredNodes =
    nodeFilter === 'all'
      ? data.resource_model.node_contention
      : data.resource_model.node_contention.filter((n) => n.node === nodeFilter)

  const filteredMeasurements = data.recent_measurements.filter(
    (m) =>
      (serviceFilter === 'all' || m.target_service === serviceFilter) &&
      (interfererFilter === 'all' || m.interferer === interfererFilter) &&
      (nodeFilter === 'all' || m.node_name === nodeFilter),
  )

  const ewmaChartData = [...data.ewma_history]
    .filter(
      (h) =>
        (serviceFilter === 'all' || h.target_service === serviceFilter) &&
        (interfererFilter === 'all' || h.interferer === interfererFilter),
    )
    .reverse()
    .map((h) => ({
      time: formatTimestamp(h.recorded_at),
      pair: `${h.target_service}/${h.interferer}`,
      observed: h.observed_s_ab,
      estimate: h.new_estimate,
    }))

  const handleLaunch = (e: FormEvent) => {
    e.preventDefault()
    setNotice(null)
    startMutation.mutate(
      {
        name: expName,
        target_node: targetNode,
        targets: serviceFilter === 'all' ? ['checkout', 'browse', 'cart'] : [serviceFilter],
        interferers:
          interfererFilter === 'all'
            ? ['cpu_intensive', 'memory_intensive', 'io_intensive', 'network_intensive']
            : [interfererFilter],
        repetitions,
        concurrency,
        measure_sec: measureSec,
        warmup_sec: 1,
        cooldown_sec: 1,
        intensity,
        lambda_ewma: lambdaEwma,
        seed: 42,
      },
      {
        onSuccess: (exp) => {
          setNotice(`Started controlled profiling experiment '${exp.id}' (${exp.pairs_total} pairs).`)
        },
      },
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Interference Analysis"
        description="Asymmetric slowdown profiling s_ab, online EWMA updates, resource-aware contention I_i, and performance-resource sizing."
        provenance={data.provenance}
        actions={
          <div className="flex items-center gap-2">
            <div className="flex rounded-lg border border-border bg-card p-0.5">
              {(['1m', '5m', '15m', '1h'] as const).map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setWindowSel(w)}
                  className={`rounded-md px-2.5 py-1 text-xs font-mono cursor-pointer ${
                    windowSel === w
                      ? 'bg-primary text-primary-foreground'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {w}
                </button>
              ))}
            </div>
            {runningExp && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => stopMutation.mutate(runningExp.id)}
                className="border-rose-500/40 text-rose-400"
              >
                <Square className="h-3.5 w-3.5" />
                Stop {runningExp.id}
              </Button>
            )}
          </div>
        }
      />

      {notice && <SuccessBanner message={notice} />}
      {(startMutation.isError || stopMutation.isError) && (
        <ErrorState
          title="Experiment control error"
          message={
            startMutation.error instanceof Error
              ? startMutation.error.message
              : 'Failed to control profiling experiment.'
          }
        />
      )}

      {/* KPI Strip */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Measured Matrix Pairs"
          value={`${measuredCells.length} / ${data.matrix.cells.length}`}
          subtext="Unmeasured pairs remain Unavailable"
          icon={<Layers className="h-4 w-4" />}
        />
        <MetricCard
          label="Max Checkout Slowdown (s_ab)"
          value={
            maxCheckoutSlowdown !== null
              ? `${(maxCheckoutSlowdown * 100).toFixed(1)}%`
              : 'Unavailable'
          }
          subtext="Measured vs isolated checkout latency"
          tone={
            maxCheckoutSlowdown === null
              ? 'default'
              : maxCheckoutSlowdown > 0.3
                ? 'bad'
                : 'good'
          }
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="Resource Model Validation (MAE)"
          value={
            data.resource_model.mae !== null
              ? data.resource_model.mae.toFixed(4)
              : 'Unavailable'
          }
          subtext={
            data.resource_model.rmse !== null
              ? `RMSE ${data.resource_model.rmse.toFixed(4)}`
              : 'Requires measured pairs'
          }
          icon={<Cpu className="h-4 w-4" />}
        />
        <MetricCard
          label="Profiling Experiments"
          value={data.experiments.length}
          subtext={
            runningExp
              ? `Running ${runningExp.pairs_completed}/${runningExp.pairs_total} pairs`
              : 'Ready for controlled sweep'
          }
          icon={<Server className="h-4 w-4" />}
        />
      </div>

      {/* Filters & Experiment Launcher */}
      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div>
              <CardTitle>Analysis Filters</CardTitle>
              <CardDescription>Filter heatmap, tables, and node contention</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Target Service</span>
              <select
                aria-label="Target Service Filter"
                value={serviceFilter}
                onChange={(e) => setServiceFilter(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-2.5 py-2 text-xs text-foreground"
              >
                <option value="all">All Services</option>
                {data.matrix.rows.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Interferer / Job</span>
              <select
                aria-label="Interferer Filter"
                value={interfererFilter}
                onChange={(e) => setInterfererFilter(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-2.5 py-2 text-xs text-foreground"
              >
                <option value="all">All Workloads</option>
                {data.matrix.cols.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Kubernetes Node</span>
              <select
                aria-label="Kubernetes Node Filter"
                value={nodeFilter}
                onChange={(e) => setNodeFilter(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-2.5 py-2 text-xs text-foreground"
              >
                <option value="all">All Nodes</option>
                {data.resource_model.node_contention.map((n) => (
                  <option key={n.node} value={n.node}>
                    {n.node}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Resource Dimension</span>
              <select
                aria-label="Resource Filter"
                value={resourceFilter}
                onChange={(e) => setResourceFilter(e.target.value)}
                className="w-full rounded-lg border border-border bg-background px-2.5 py-2 text-xs text-foreground"
              >
                <option value="all">All (CPU, Mem, IO, Net)</option>
                <option value="cpu">CPU Sensitivity</option>
                <option value="memory">Memory Sensitivity</option>
                <option value="io">Disk I/O Sensitivity</option>
                <option value="network">Network Sensitivity</option>
              </select>
            </label>
          </CardContent>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader>
            <div>
              <CardTitle>Launch Controlled Profiling Experiment</CardTitle>
              <CardDescription>
                Executes A-alone, B-alone, and A+B co-located bursts with warmup &amp; cooldown
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleLaunch} className="grid gap-3 sm:grid-cols-3">
              <label className="space-y-1 text-xs sm:col-span-2">
                <span className="text-muted-foreground">Experiment Name</span>
                <input
                  value={expName}
                  onChange={(e) => setExpName(e.target.value)}
                  className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs text-foreground"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="text-muted-foreground">Target Node</span>
                <input
                  value={targetNode}
                  onChange={(e) => setTargetNode(e.target.value)}
                  className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="text-muted-foreground">Repetitions (1–5)</span>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={repetitions}
                  onChange={(e) => setRepetitions(Number(e.target.value))}
                  className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="text-muted-foreground">Concurrency (1–12)</span>
                <input
                  type="number"
                  min={1}
                  max={12}
                  value={concurrency}
                  onChange={(e) => setConcurrency(Number(e.target.value))}
                  className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="text-muted-foreground">Window (s) / Intensity</span>
                <div className="flex gap-2">
                  <input
                    type="number"
                    min={2}
                    max={20}
                    value={measureSec}
                    onChange={(e) => setMeasureSec(Number(e.target.value))}
                    className="w-1/2 rounded-lg border border-border bg-background px-2 py-1.5 font-mono text-xs text-foreground"
                  />
                  <input
                    type="number"
                    min={1}
                    max={5}
                    value={intensity}
                    onChange={(e) => setIntensity(Number(e.target.value))}
                    className="w-1/2 rounded-lg border border-border bg-background px-2 py-1.5 font-mono text-xs text-foreground"
                  />
                </div>
              </label>
              <label className="space-y-1 text-xs">
                <span className="text-muted-foreground">EWMA Lambda (0–1)</span>
                <input
                  type="number"
                  step="0.05"
                  min={0.05}
                  max={1}
                  value={lambdaEwma}
                  onChange={(e) => setLambdaEwma(Number(e.target.value))}
                  className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground"
                />
              </label>
              <div className="flex items-end sm:col-span-2 justify-end">
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={Boolean(runningExp) || startMutation.isPending}
                >
                  <Play className="h-3.5 w-3.5" />
                  {startMutation.isPending ? 'Starting...' : 'Run Profiling Sweep'}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>

      {/* Asymmetric Pairwise Heatmap */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Pairwise Asymmetric Interference Matrix (s_ab)</CardTitle>
            <CardDescription>
              Row = affected service (A), Column = co-located interferer (B). s_ab = (T_ab - T_a) / T_a
            </CardDescription>
          </div>
          <Badge variant={measuredCells.length > 0 ? 'actual' : 'unavailable'}>
            {measuredCells.length > 0 ? 'Measured Matrix' : 'No Pairs Measured Yet'}
          </Badge>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full border-separate border-spacing-1.5 text-xs">
            <thead>
              <tr>
                <th className="p-2 text-left font-medium text-muted-foreground">Target \ Interferer</th>
                {visibleCols.map((col) => (
                  <th key={col} className="p-2 text-center font-mono text-[11px] text-muted-foreground">
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visibleRows.map((row) => (
                <tr key={row}>
                  <td className="p-2 font-mono font-medium text-foreground">{row}</td>
                  {visibleCols.map((col) => {
                    if (row === col) {
                      return (
                        <td
                          key={col}
                          className="rounded-lg border border-border bg-muted/10 p-2 text-center font-mono text-[11px] text-muted-foreground"
                        >
                          self
                        </td>
                      )
                    }
                    const cell = cellLookup.get(`${row}::${col}`)
                    const val = cell?.effective_s_ab ?? null
                    return (
                      <td
                        key={col}
                        className={`rounded-lg border p-2 text-center ${cellToneClass(val)}`}
                      >
                        <div className="font-mono text-xs font-semibold">
                          {val !== null ? `${(val * 100).toFixed(1)}%` : '—'}
                        </div>
                        <div className="text-[10px] opacity-80">
                          {cell && cell.sample_count > 0
                            ? `n=${cell.sample_count} · ${cell.confidence}`
                            : 'unmeasured'}
                        </div>
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      {/* EWMA Trajectory & Node Contention */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Online EWMA Interference Trajectory</CardTitle>
              <CardDescription>Observed s_obs vs smoothed estimate s_hat(t+1)</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="h-64 w-full min-w-0">
            {ewmaChartData.length === 0 ? (
              <EmptyState
                title="No EWMA updates recorded"
                description="Run a controlled profiling experiment or submit an observation to track online interference adaptation."
              />
            ) : (
              <ResponsiveContainer width="100%" height={224} minWidth={0}>
                <LineChart data={ewmaChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f131a',
                      borderColor: '#1f2735',
                      borderRadius: '8px',
                      fontSize: '12px',
                    }}
                  />
                  <Line type="monotone" dataKey="observed" name="Observed s_obs" stroke="#f59e0b" isAnimationActive={false} />
                  <Line type="monotone" dataKey="estimate" name="EWMA s_hat" stroke="#3b82f6" isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Node-Level Contention &amp; Sensitivity</CardTitle>
              <CardDescription>Resource-aware interference score I_i per Kind node</CardDescription>
            </div>
            <Badge variant={data.resource_model.provenance}>
              {data.resource_model.provenance}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="h-40 w-full min-w-0">
              <ResponsiveContainer width="100%" height={150} minWidth={0}>
                <BarChart data={filteredNodes}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis dataKey="node" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f131a',
                      borderColor: '#1f2735',
                      borderRadius: '8px',
                      fontSize: '12px',
                    }}
                  />
                  <Bar
                    dataKey="predicted_interference_score"
                    name="Predicted I_i Sum"
                    fill="#6366f1"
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
                    <th className="pb-1.5 pr-3 font-medium">Service</th>
                    {(resourceFilter === 'all' || resourceFilter === 'cpu') && (
                      <th className="pb-1.5 pr-3 font-medium">CPU σ</th>
                    )}
                    {(resourceFilter === 'all' || resourceFilter === 'memory') && (
                      <th className="pb-1.5 pr-3 font-medium">Mem σ</th>
                    )}
                    {(resourceFilter === 'all' || resourceFilter === 'io') && (
                      <th className="pb-1.5 pr-3 font-medium">I/O σ</th>
                    )}
                    {(resourceFilter === 'all' || resourceFilter === 'network') && (
                      <th className="pb-1.5 font-medium">Net σ</th>
                    )}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data.resource_model.sensitivities.map((s) => (
                    <tr key={s.service}>
                      <td className="py-1.5 pr-3 font-mono">{s.service}</td>
                      {(resourceFilter === 'all' || resourceFilter === 'cpu') && (
                        <td className="py-1.5 pr-3 font-mono">{s.cpu_sensitivity}</td>
                      )}
                      {(resourceFilter === 'all' || resourceFilter === 'memory') && (
                        <td className="py-1.5 pr-3 font-mono">{s.memory_sensitivity}</td>
                      )}
                      {(resourceFilter === 'all' || resourceFilter === 'io') && (
                        <td className="py-1.5 pr-3 font-mono">{s.io_sensitivity}</td>
                      )}
                      {(resourceFilter === 'all' || resourceFilter === 'network') && (
                        <td className="py-1.5 font-mono">{s.network_sensitivity}</td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Performance-Resource Curves & Model Validation */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Performance-Resource Profiling &amp; Sizing</CardTitle>
            <CardDescription>
              Evaluates Throughput(φ) = α(φ - β) and Delay(φ) = φ^γ; flags unsuitable fits honestly
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="pb-2 pr-3 font-medium">Service</th>
                <th className="pb-2 pr-3 font-medium">Samples</th>
                <th className="pb-2 pr-3 font-medium">Throughput α / R²</th>
                <th className="pb-2 pr-3 font-medium">Delay γ / R²</th>
                <th className="pb-2 pr-3 font-medium">Min CPU / Replicas</th>
                <th className="pb-2 font-medium">Suitability</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.perf_resource_fits.map((f) => (
                <tr key={f.service}>
                  <td className="py-2 pr-3 font-mono">{f.service}</td>
                  <td className="py-2 pr-3 font-mono">{f.sample_count}</td>
                  <td className="py-2 pr-3 font-mono">
                    {f.alpha_f !== null ? `${f.alpha_f} / R²=${f.throughput_r2}` : '—'}
                  </td>
                  <td className="py-2 pr-3 font-mono">
                    {f.gamma_f !== null ? `${f.gamma_f} / R²=${f.delay_r2}` : '—'}
                  </td>
                  <td className="py-2 pr-3 font-mono">
                    {f.recommended_min_cpu_cores !== null
                      ? `${f.recommended_min_cpu_cores} cores (${f.recommended_replicas} rep)`
                      : 'Unavailable'}
                  </td>
                  <td className="py-2">
                    <Badge variant={f.suitable ? 'actual' : 'simulated'}>
                      {f.suitable ? 'Suitable' : 'Unsuitable / Needs Data'}
                    </Badge>
                    <div className="mt-0.5 text-[11px] text-muted-foreground">
                      {f.suitability_reason}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      {/* Pairwise Measurements & Experiment History */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Workload-Pair Measurements ({filteredMeasurements.length})</CardTitle>
              <CardDescription>Isolated (T_a) vs Co-located (T_ab) latency &amp; slowdowns</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="max-h-72 overflow-y-auto">
            {filteredMeasurements.length === 0 ? (
              <p className="text-xs text-muted-foreground">No pair measurements match the active filters.</p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="pb-2 pr-3 font-medium">Pair (A / B)</th>
                    <th className="pb-2 pr-3 font-medium">T_a ms</th>
                    <th className="pb-2 pr-3 font-medium">T_ab ms</th>
                    <th className="pb-2 pr-3 font-medium">s_ab</th>
                    <th className="pb-2 font-medium">s_ba</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filteredMeasurements.map((m) => (
                    <tr key={m.id}>
                      <td className="py-2 pr-3 font-mono">
                        {m.target_service} / {m.interferer}
                      </td>
                      <td className="py-2 pr-3 font-mono">{m.t_a_mean_ms}</td>
                      <td className="py-2 pr-3 font-mono">{m.t_ab_mean_ms}</td>
                      <td className="py-2 pr-3 font-mono">{(m.s_ab * 100).toFixed(1)}%</td>
                      <td className="py-2 font-mono">
                        {m.s_ba !== null ? `${(m.s_ba * 100).toFixed(1)}%` : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Profiling Experiment History ({data.experiments.length})</CardTitle>
              <CardDescription>Persisted controlled profiling sweeps</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="max-h-72 overflow-y-auto">
            {data.experiments.length === 0 ? (
              <p className="text-xs text-muted-foreground">No profiling experiments run yet.</p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="pb-2 pr-3 font-medium">Experiment</th>
                    <th className="pb-2 pr-3 font-medium">Node</th>
                    <th className="pb-2 pr-3 font-medium">Pairs</th>
                    <th className="pb-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data.experiments.map((exp) => (
                    <tr key={exp.id}>
                      <td className="py-2 pr-3">
                        <div className="font-medium text-foreground">{exp.name}</div>
                        <div className="font-mono text-[10px] text-muted-foreground">{exp.id}</div>
                      </td>
                      <td className="py-2 pr-3 font-mono text-muted-foreground">{exp.target_node}</td>
                      <td className="py-2 pr-3 font-mono">
                        {exp.pairs_completed}/{exp.pairs_total}
                      </td>
                      <td className="py-2">
                        <Badge
                          variant={
                            exp.status === 'running'
                              ? 'active'
                              : exp.status === 'completed'
                                ? 'actual'
                                : 'danger'
                          }
                        >
                          {exp.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="py-3.5 text-[11px] text-muted-foreground">
          <span className="font-semibold text-foreground">Measurement &amp; Model Scope: </span>
          {data.limitations.join(' ')}
        </CardContent>
      </Card>
    </div>
  )
}
