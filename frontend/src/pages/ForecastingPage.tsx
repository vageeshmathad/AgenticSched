import { useState, type FormEvent } from 'react'
import { Activity, Clock, Database, Play, TrendingUp } from 'lucide-react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  useForecastingOverviewQuery,
  useForecastSeriesQuery,
  useRunForecastingMutation,
} from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState, SuccessBanner } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'
import type {
  ForecastModelName,
  ForecastScenario,
  ForecastSource,
  RequestClass,
} from '@/types/api'

const REQUEST_CLASSES: RequestClass[] = ['login', 'browse', 'cart', 'checkout', 'background']
const ALL_MODELS: { id: ForecastModelName; label: string }[] = [
  { id: 'moving_average', label: 'Moving Average' },
  { id: 'holt_winters', label: 'Holt-Winters' },
  { id: 'gru', label: 'GRU (Gated >=120)' },
  { id: 'lstm', label: 'LSTM (Gated >=120)' },
]

export function ForecastingPage() {
  const [selectedClass, setSelectedClass] = useState<RequestClass>('checkout')
  const [selectedModel, setSelectedModel] = useState<ForecastModelName>('holt_winters')
  const [source, setSource] = useState<ForecastSource>('synthetic_trace')
  const [scenario, setScenario] = useState<ForecastScenario>('flash_sale')
  const [horizonSteps, setHorizonSteps] = useState(12)
  const [stepSeconds, setStepSeconds] = useState(30)
  const [syntheticPoints, setSyntheticPoints] = useState(150)
  const [seed, setSeed] = useState(42)
  const [notice, setNotice] = useState<string | null>(null)

  const overviewQuery = useForecastingOverviewQuery()
  const runMutation = useRunForecastingMutation()

  const activeRunForClass = overviewQuery.data?.latest_runs.find(
    (r) => r.request_class === selectedClass && r.status === 'completed',
  )
  const seriesQuery = useForecastSeriesQuery(
    selectedClass,
    selectedModel,
    Boolean(activeRunForClass),
  )

  if (overviewQuery.isLoading) {
    return <LoadingState label="Loading Load Forecasting Engine and model evaluations..." />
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
  const completedRuns = overview.latest_runs.filter((r) => r.status === 'completed')
  const latestForClass = overview.latest_runs.find((r) => r.request_class === selectedClass)

  const handleRun = (e: FormEvent) => {
    e.preventDefault()
    setNotice(null)
    runMutation.mutate(
      {
        request_classes: REQUEST_CLASSES,
        source,
        scenario,
        horizon_steps: horizonSteps,
        step_seconds: stepSeconds,
        synthetic_points: syntheticPoints,
        seed,
        models: ['moving_average', 'holt_winters', 'gru', 'lstm'],
      },
      {
        onSuccess: (runs) => {
          const okCount = runs.filter((r) => r.status === 'completed').length
          setNotice(
            `Forecast pipeline finished across ${runs.length} classes (${okCount} completed).`,
          )
        },
      },
    )
  }

  const chartData = (seriesQuery.data?.points ?? []).slice(-70).map((pt) => ({
    label: `#${pt.step_index}`,
    split: pt.split,
    actual: pt.actual_rps,
    predicted: pt.predicted_rps,
    lower95: pt.lower_95,
    upper95: pt.upper_95,
  }))

  return (
    <div className="space-y-6">
      <PageHeader
        title="Load Forecasting Engine"
        description="Chronological arrival-rate prediction per request class using Moving Average, Holt-Winters, and data-gated GRU/LSTM."
        provenance={overview.data_provenance}
        actions={
          <Badge variant="default" className="font-mono text-xs">
            Snapshots: {overview.actual_monitoring_points_available}
          </Badge>
        }
      />

      {notice && <SuccessBanner message={notice} />}
      {runMutation.isError && (
        <ErrorState message={(runMutation.error as Error).message} />
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Evaluated Classes"
          value={`${completedRuns.length} / 5`}
          subtext="login, browse, cart, checkout, background"
          icon={<TrendingUp className="h-4 w-4" />}
        />
        <MetricCard
          label="Actual Telemetry"
          value={overview.actual_monitoring_points_available}
          subtext="Persisted Prometheus snapshots"
          icon={<Database className="h-4 w-4" />}
        />
        <MetricCard
          label="Forecast Freshness"
          value={
            overview.freshness_age_sec !== null ? `${overview.freshness_age_sec}s` : 'Unavailable'
          }
          subtext="Age of latest forecast run"
          icon={<Clock className="h-4 w-4" />}
        />
        <MetricCard
          label="Selected Class Best"
          value={latestForClass?.best_model ?? 'None'}
          subtext={
            latestForClass ? `Provenance: ${latestForClass.data_provenance}` : 'No run yet'
          }
          icon={<Activity className="h-4 w-4" />}
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Run Forecasting Pipeline</CardTitle>
          <CardDescription>
            Choose actual Prometheus telemetry or clearly labeled synthetic validation traces
            (flash-sale / gradual-drift). Sequence models require &ge;120 chronological points.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="grid grid-cols-1 gap-4 md:grid-cols-6">
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Data Source</span>
              <select
                value={source}
                onChange={(e) => setSource(e.target.value as ForecastSource)}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              >
                <option value="synthetic_trace">Synthetic Validation Trace</option>
                <option value="actual_monitoring">Actual Prometheus Monitoring</option>
                <option value="auto">Auto (Actual if &ge;12 pts)</option>
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Scenario</span>
              <select
                value={scenario}
                onChange={(e) => setScenario(e.target.value as ForecastScenario)}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              >
                <option value="flash_sale">Flash Sale Spike</option>
                <option value="gradual_drift">Gradual Workload Drift</option>
                <option value="high_checkout">High Checkout Burst</option>
                <option value="steady">Steady Baseline</option>
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Horizon (steps)</span>
              <input
                type="number"
                min={1}
                max={48}
                value={horizonSteps}
                onChange={(e) => setHorizonSteps(Number(e.target.value))}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              />
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Synthetic Points</span>
              <input
                type="number"
                min={30}
                max={360}
                value={syntheticPoints}
                onChange={(e) => setSyntheticPoints(Number(e.target.value))}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              />
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Step (sec) / Seed</span>
              <div className="flex gap-2">
                <input
                  type="number"
                  min={10}
                  max={300}
                  value={stepSeconds}
                  onChange={(e) => setStepSeconds(Number(e.target.value))}
                  className="w-1/2 rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                />
                <input
                  type="number"
                  min={0}
                  value={seed}
                  onChange={(e) => setSeed(Number(e.target.value))}
                  className="w-1/2 rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                />
              </div>
            </label>
            <div className="flex items-end">
              <Button type="submit" disabled={runMutation.isPending} className="w-full gap-2">
                <Play className="h-4 w-4" />
                {runMutation.isPending ? 'Training...' : 'Run Forecasts'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {REQUEST_CLASSES.map((cls) => (
            <Button
              key={cls}
              variant={selectedClass === cls ? 'primary' : 'secondary'}
              size="sm"
              onClick={() => setSelectedClass(cls)}
              className="capitalize"
            >
              {cls}
            </Button>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          {ALL_MODELS.map((m) => (
            <Button
              key={m.id}
              variant={selectedModel === m.id ? 'primary' : 'ghost'}
              size="sm"
              onClick={() => setSelectedModel(m.id)}
            >
              {m.label}
            </Button>
          ))}
        </div>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="text-base capitalize">
                {selectedClass} — Actual vs Predicted RPS ({selectedModel.replace('_', ' ')})
              </CardTitle>
              <CardDescription>
                Chronological test evaluation + {horizonSteps}-step future horizon with 95%
                prediction intervals.
              </CardDescription>
            </div>
            {seriesQuery.data && (
              <Badge variant={seriesQuery.data.run.data_provenance} className="font-mono text-xs uppercase">
                {seriesQuery.data.run.data_provenance} · {seriesQuery.data.run.scenario}
              </Badge>
            )}
          </div>
        </CardHeader>
        <CardContent>
          {!activeRunForClass ? (
            <EmptyState
              title={`No completed forecast for ${selectedClass}`}
              description={
                latestForClass?.note ??
                'Run the forecasting pipeline above to generate chronological predictions.'
              }
            />
          ) : seriesQuery.isLoading ? (
            <LoadingState label={`Loading ${selectedClass} forecast series...`} />
          ) : seriesQuery.isError ? (
            <ErrorState message={(seriesQuery.error as Error).message} />
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height={272} minWidth={0}>
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} unit=" rps" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f131a',
                      borderColor: '#1f2735',
                      borderRadius: '8px',
                      fontSize: '12px',
                    }}
                  />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="actual"
                    name="Actual RPS"
                    stroke="#38bdf8"
                    strokeWidth={2}
                    dot={false}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="predicted"
                    name="Predicted RPS"
                    stroke="#10b981"
                    strokeWidth={2}
                    dot={{ r: 2 }}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="upper95"
                    name="Upper 95%"
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    strokeWidth={1.5}
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="lower95"
                    name="Lower 95%"
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    strokeWidth={1.5}
                    dot={false}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Model Accuracy Comparison ({selectedClass})</CardTitle>
            <CardDescription>
              Held-out chronological test split metrics (RMSE, MAE, zero-guarded MAPE).
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!latestForClass || latestForClass.evaluations.length === 0 ? (
              <EmptyState
                title="No model evaluations yet"
                description={latestForClass?.note ?? 'Trigger a forecast run to compare models.'}
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="py-2 pr-3">Model</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 pr-3">RMSE</th>
                      <th className="py-2 pr-3">MAE</th>
                      <th className="py-2">MAPE %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {latestForClass.evaluations.map((ev) => (
                      <tr key={ev.model_name} className="border-b border-border/50">
                        <td className="py-2 pr-3 font-medium">
                          {ev.model_name}
                          {latestForClass.best_model === ev.model_name && (
                            <Badge variant="active" className="ml-2 text-[10px]">
                              Best
                            </Badge>
                          )}
                        </td>
                        <td className="py-2 pr-3">
                          <Badge variant="default" className="text-[10px]">
                            {ev.status}
                          </Badge>
                        </td>
                        <td className="py-2 pr-3 font-mono">
                          {ev.rmse !== null ? ev.rmse.toFixed(4) : '—'}
                        </td>
                        <td className="py-2 pr-3 font-mono">
                          {ev.mae !== null ? ev.mae.toFixed(4) : '—'}
                        </td>
                        <td className="py-2 font-mono">
                          {ev.mape_percent !== null ? `${ev.mape_percent.toFixed(2)}%` : 'N/A'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Training & Evaluation History</CardTitle>
            <CardDescription>Persisted forecast runs with provenance and split sizes.</CardDescription>
          </CardHeader>
          <CardContent>
            {overview.history.length === 0 ? (
              <EmptyState
                title="No historical runs"
                description="Run the pipeline to persist forecast history."
              />
            ) : (
              <div className="max-h-64 overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="py-2 pr-2">Class</th>
                      <th className="py-2 pr-2">Source</th>
                      <th className="py-2 pr-2">Best</th>
                      <th className="py-2 pr-2">Pts</th>
                      <th className="py-2">Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.history.slice(0, 12).map((r) => (
                      <tr key={r.id} className="border-b border-border/50">
                        <td className="py-1.5 pr-2 font-medium capitalize">{r.request_class}</td>
                        <td className="py-1.5 pr-2 font-mono text-[11px]">{r.data_source}</td>
                        <td className="py-1.5 pr-2">{r.best_model ?? r.status}</td>
                        <td className="py-1.5 pr-2 font-mono">{r.total_points}</td>
                        <td className="py-1.5 text-muted-foreground">
                          {formatTimestamp(r.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
