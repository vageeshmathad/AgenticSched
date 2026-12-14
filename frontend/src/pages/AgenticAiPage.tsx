import { useState, type FormEvent } from 'react'
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Play,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  Wrench,
} from 'lucide-react'
import {
  useAgentOverviewQuery,
  useReviewRecommendationMutation,
  useRunAgentDecisionMutation,
} from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState, SuccessBanner } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'
import type { OptScenario, OptSource } from '@/types/api'

const CONFIDENCE_TONE: Record<string, 'actual' | 'synthetic' | 'danger' | 'unavailable'> = {
  high_evidence: 'actual',
  moderate_evidence: 'synthetic',
  low_evidence: 'unavailable',
  insufficient_evidence: 'danger',
}

export function AgenticAiPage() {
  const [scenario, setScenario] = useState<OptScenario>('flash_sale')
  const [source, setSource] = useState<OptSource>('auto')
  const [seed, setSeed] = useState(42)
  const [reviewComment, setReviewComment] = useState('')
  const [actorRole, setActorRole] = useState<'operator' | 'viewer'>('operator')
  const [notice, setNotice] = useState<string | null>(null)

  const overviewQuery = useAgentOverviewQuery()
  const runMutation = useRunAgentDecisionMutation()
  const reviewMutation = useReviewRecommendationMutation()

  if (overviewQuery.isLoading) {
    return <LoadingState label="Loading Agentic AI Supervisor and decision evidence..." />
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
  const { supervisor, current_assessment: assess } = overview
  const latestDec = runMutation.data ?? overview.latest_decision
  const activeRec = latestDec?.recommendation ?? overview.recommendations[0] ?? null

  const handleRunCycle = (e: FormEvent) => {
    e.preventDefault()
    setNotice(null)
    runMutation.mutate(
      { scenario, source, seed, trigger: 'manual_operator' },
      {
        onSuccess: (dec) => {
          setNotice(
            `Decision ${dec.id} (${dec.decision_mode}) completed: ${dec.situation_type} -> ${dec.recommendation?.action_type ?? dec.status}. Proposal-only.`,
          )
        },
      },
    )
  }

  const handleReview = (action: 'approve' | 'reject') => {
    if (!activeRec) return
    setNotice(null)
    reviewMutation.mutate(
      {
        recommendationId: activeRec.id,
        action,
        comment: reviewComment,
        role: actorRole,
      },
      {
        onSuccess: (updated) => {
          setReviewComment('')
          setNotice(
            `Recommendation ${updated.id} ${updated.status} by ${actorRole}. Proposal-only (no Kubernetes changes applied).`,
          )
        },
      },
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Agentic AI Supervisor"
        description="Explainable, tool-using supervisory control loop over Monitoring, Forecasting, Interference, and Multi-Objective Optimization. Proposal-only with human approval."
        provenance={assess.data_provenance}
        actions={
          <div className="flex items-center gap-2">
            <Badge variant={supervisor.llm_operational ? 'actual' : 'synthetic'}>
              {supervisor.llm_operational
                ? `LLM: ${supervisor.llm_provider}`
                : 'Deterministic Fallback Active'}
            </Badge>
            <Badge variant="default">Proposal-Only Mode</Badge>
          </div>
        }
      />

      {notice && <SuccessBanner message={notice} />}
      {runMutation.isError && <ErrorState message={(runMutation.error as Error).message} />}
      {reviewMutation.isError && <ErrorState message={(reviewMutation.error as Error).message} />}

      {/* A. Supervisor Overview */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Supervisor Mode"
          value={supervisor.decision_mode === 'llm_assisted' ? 'LLM Assisted' : 'Rule Fallback'}
          subtext={`Provider: ${supervisor.llm_provider} | Key: ${supervisor.llm_key_configured ? 'Yes' : 'No'}`}
          icon={<Bot className="h-4 w-4" />}
        />
        <MetricCard
          label="Assessed Situation"
          value={assess.situation_type.replaceAll('_', ' ')}
          subtext={`Severity: ${assess.severity}`}
          tone={assess.severity === 'critical' ? 'bad' : assess.severity === 'warning' ? 'warn' : 'good'}
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="Evidence Confidence"
          value={assess.confidence_level.replaceAll('_', ' ')}
          subtext={`Freshness: ${assess.freshness_sec !== null ? `${assess.freshness_sec}s` : 'Unavailable'}`}
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <MetricCard
          label="Pending Reviews"
          value={supervisor.pending_recommendations_count}
          subtext={`Autonomous K8s Exec: Disabled`}
          icon={<ClipboardCheck className="h-4 w-4" />}
        />
      </div>

      {/* Run Decision Cycle */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Trigger Supervisory Decision Cycle</CardTitle>
          <CardDescription>
            Executes Observation &rarr; Situation Assessment &rarr; Planning &rarr; Whitelisted Tools
            &rarr; Optimization &rarr; 11-Point Guardrail Validation.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRunCycle} className="grid grid-cols-1 gap-4 md:grid-cols-4">
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Scenario Policy</span>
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
              <span className="text-muted-foreground">Telemetry Source</span>
              <select
                value={source}
                onChange={(e) => setSource(e.target.value as OptSource)}
                className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
              >
                <option value="auto">Auto (Live Kind / Prom)</option>
                <option value="actual_cluster">Actual Cluster Strictly</option>
                <option value="synthetic_experiment">Synthetic Experiment</option>
              </select>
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
                {runMutation.isPending ? 'Evaluating...' : 'Run Supervisor Cycle'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* B. Live Situation Assessment + C. Decision Lifecycle */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="text-base">Situation Assessment &amp; Evidence Quality</CardTitle>
              <Badge variant={CONFIDENCE_TONE[assess.confidence_level] ?? 'default'}>
                {assess.confidence_level}
              </Badge>
            </div>
            <CardDescription>
              Deterministic thresholds over Kubernetes, Prometheus, Forecasting, and Phase 5 Interference.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {assess.affected_services.map((s) => (
                <Badge key={s} variant="default" className="font-mono text-[10px]">
                  svc:{s}
                </Badge>
              ))}
              {assess.relevant_classes.map((c) => (
                <Badge key={c} variant="synthetic" className="font-mono text-[10px]">
                  class:{c}
                </Badge>
              ))}
            </div>
            <div>
              <div className="mb-1 font-medium text-foreground">Detected Risks</div>
              <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                {assess.detected_risks.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
            <div>
              <div className="mb-1 font-medium text-foreground">Evidence Checks</div>
              <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                {assess.evidence_reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Inspectable Decision Workflow</CardTitle>
            <CardDescription>
              {latestDec
                ? `Decision ${latestDec.id} (${latestDec.decision_mode}) triggered by ${latestDec.trigger}`
                : 'No decision cycle executed yet.'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!latestDec ? (
              <EmptyState
                title="No decision cycle yet"
                description="Trigger a supervisory cycle above to inspect reasoning, tools, and guardrails."
              />
            ) : (
              <div className="space-y-2.5 text-xs">
                {latestDec.workflow_steps.map((ws) => (
                  <div
                    key={ws.step}
                    className="flex items-start justify-between gap-3 rounded-lg border border-border bg-muted/15 p-2.5"
                  >
                    <div>
                      <div className="font-mono font-medium capitalize text-foreground">
                        {ws.step.replaceAll('_', ' ')}
                      </div>
                      <div className="mt-0.5 text-muted-foreground">{ws.detail}</div>
                    </div>
                    <Badge
                      variant={
                        ws.status === 'completed'
                          ? 'actual'
                          : ws.status === 'failed'
                            ? 'danger'
                            : 'unavailable'
                      }
                      className="text-[10px]"
                    >
                      {ws.status}
                    </Badge>
                  </div>
                ))}
                <p className="rounded-lg border border-border bg-muted/10 p-2.5 text-muted-foreground">
                  {latestDec.explanation}
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* E. Recommendation Workspace + F. Human Review */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle className="text-base">Proposed Recommendation &amp; Guardrails</CardTitle>
                <CardDescription>
                  {activeRec
                    ? `${activeRec.id} | Action: ${activeRec.action_type} | Opt Run: ${activeRec.optimization_run_id ?? 'None'}`
                    : 'Run a decision cycle to generate a validated recommendation.'}
                </CardDescription>
              </div>
              {activeRec && (
                <Badge
                  variant={
                    activeRec.status === 'approved'
                      ? 'actual'
                      : activeRec.status === 'rejected'
                        ? 'danger'
                        : activeRec.status === 'awaiting_review'
                          ? 'synthetic'
                          : 'unavailable'
                  }
                >
                  {activeRec.status}
                </Badge>
              )}
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {!activeRec ? (
              <EmptyState
                title="No recommendation generated"
                description="Start a supervisor cycle to compute and validate scheduling proposals."
              />
            ) : (
              <>
                <div className="grid grid-cols-4 gap-2 text-center text-xs">
                  <div className="rounded border border-border bg-muted/15 p-2">
                    <div className="text-[10px] text-muted-foreground">Checkout Est</div>
                    <div className="font-mono font-semibold">
                      {activeRec.checkout_latency_ms !== null
                        ? `${activeRec.checkout_latency_ms}ms`
                        : '—'}
                    </div>
                  </div>
                  <div className="rounded border border-border bg-muted/15 p-2">
                    <div className="text-[10px] text-muted-foreground">SLA Viol</div>
                    <div className="font-mono font-semibold">
                      {activeRec.sla_violation_rate !== null
                        ? `${(activeRec.sla_violation_rate * 100).toFixed(1)}%`
                        : '—'}
                    </div>
                  </div>
                  <div className="rounded border border-border bg-muted/15 p-2">
                    <div className="text-[10px] text-muted-foreground">Replicas</div>
                    <div className="font-mono font-semibold">{activeRec.total_replicas ?? '—'}</div>
                  </div>
                  <div className="rounded border border-border bg-muted/15 p-2">
                    <div className="text-[10px] text-muted-foreground">Migrations</div>
                    <div className="font-mono font-semibold">{activeRec.total_migrations ?? '—'}</div>
                  </div>
                </div>

                {activeRec.expected_delta.service_changes &&
                  activeRec.expected_delta.service_changes.length > 0 && (
                    <div className="max-h-40 overflow-y-auto">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b border-border text-muted-foreground">
                            <th className="py-1 pr-2">Service</th>
                            <th className="py-1 pr-2">Curr &rarr; Rec</th>
                            <th className="py-1">Placement</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeRec.expected_delta.service_changes.map((sc) => (
                            <tr key={sc.service} className="border-b border-border/40">
                              <td className="py-1 pr-2 font-medium">{sc.service}</td>
                              <td className="py-1 pr-2 font-mono">
                                {sc.current_replicas} &rarr; {sc.recommended_replicas} (
                                {sc.delta >= 0 ? `+${sc.delta}` : sc.delta})
                              </td>
                              <td className="py-1 font-mono text-[10px] text-muted-foreground">
                                {Object.entries(sc.node_distribution)
                                  .map(([n, c]) => `${n}:${c}`)
                                  .join(', ')}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                <div className="space-y-1 text-xs">
                  <div className="font-medium text-foreground">Deterministic Guardrail Checks</div>
                  <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
                    {activeRec.validation_results.map((vc) => (
                      <div
                        key={vc.check_name}
                        className="flex items-center gap-1.5 rounded border border-border/60 px-2 py-1"
                      >
                        {vc.passed ? (
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                        ) : (
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
                        )}
                        <span className="truncate font-mono text-[10px]">{vc.check_name}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Human-in-the-Loop Review</CardTitle>
            <CardDescription>
              Role-gated approval logs human sign-off only; Phase 8 never mutates live Kubernetes deployments.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {!activeRec ? (
              <EmptyState
                title="No recommendation awaiting review"
                description="Generate a validated recommendation first."
              />
            ) : (
              <>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <label className="space-y-1 text-xs">
                    <span className="text-muted-foreground">Reviewer Role (RBAC Check)</span>
                    <select
                      value={actorRole}
                      onChange={(e) => setActorRole(e.target.value as 'operator' | 'viewer')}
                      className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
                    >
                      <option value="operator">Operator (Authorized)</option>
                      <option value="viewer">Viewer (Read-Only / 403 Test)</option>
                    </select>
                  </label>
                  <label className="space-y-1 text-xs">
                    <span className="text-muted-foreground">Review Comment (Optional)</span>
                    <input
                      type="text"
                      value={reviewComment}
                      onChange={(e) => setReviewComment(e.target.value)}
                      placeholder="Verified SLA headroom & migration cost"
                      className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-sm"
                    />
                  </label>
                </div>

                <div className="flex gap-3">
                  <Button
                    type="button"
                    disabled={
                      reviewMutation.isPending || activeRec.status !== 'awaiting_review'
                    }
                    onClick={() => handleReview('approve')}
                    className="gap-2"
                  >
                    <ThumbsUp className="h-4 w-4" />
                    Approve Proposal
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={
                      reviewMutation.isPending || activeRec.status !== 'awaiting_review'
                    }
                    onClick={() => handleReview('reject')}
                    className="gap-2"
                  >
                    <ThumbsDown className="h-4 w-4" />
                    Reject Proposal
                  </Button>
                </div>

                <div>
                  <div className="mb-1.5 text-xs font-medium text-foreground">Review Audit Log</div>
                  {activeRec.reviews.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      No human review recorded yet for {activeRec.id}.
                    </p>
                  ) : (
                    <div className="space-y-1.5 text-xs">
                      {activeRec.reviews.map((rv) => (
                        <div
                          key={rv.id}
                          className="rounded border border-border bg-muted/15 px-2.5 py-1.5"
                        >
                          <span className="font-mono font-semibold uppercase">{rv.action}</span> by{' '}
                          <span className="font-mono">
                            {rv.reviewer_role}:{rv.reviewer_id}
                          </span>{' '}
                          at {formatTimestamp(rv.reviewed_at)}
                          {rv.comment ? ` — "${rv.comment}"` : ''}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {/* D. Tool Execution Log + G. Activity & Policies */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Wrench className="h-4 w-4" />
              Whitelisted Tool Call Evidence
            </CardTitle>
            <CardDescription>
              Typed allowlisted tool invocations for the latest decision cycle.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!latestDec || latestDec.tool_calls.length === 0 ? (
              <EmptyState
                title="No tool calls recorded"
                description="Run a supervisory cycle to inspect tool-call latency and outputs."
              />
            ) : (
              <div className="max-h-64 overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="py-1.5 pr-2">#</th>
                      <th className="py-1.5 pr-2">Tool</th>
                      <th className="py-1.5 pr-2">Status</th>
                      <th className="py-1.5">Duration</th>
                    </tr>
                  </thead>
                  <tbody>
                    {latestDec.tool_calls.map((tc) => (
                      <tr key={`${tc.step_order}-${tc.tool_name}`} className="border-b border-border/40">
                        <td className="py-1.5 pr-2 font-mono">{tc.step_order}</td>
                        <td className="py-1.5 pr-2 font-mono font-medium">{tc.tool_name}</td>
                        <td className="py-1.5 pr-2">
                          <Badge
                            variant={tc.status === 'ok' ? 'actual' : 'danger'}
                            className="text-[10px]"
                          >
                            {tc.status}
                          </Badge>
                        </td>
                        <td className="py-1.5 font-mono">{tc.duration_ms.toFixed(1)}ms</td>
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
            <CardTitle className="text-base">Agent Activity &amp; Policy Thresholds</CardTitle>
            <CardDescription>
              Auditable supervisor event feed across decisions and scenario guardrails.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {overview.activity_timeline.length === 0 ? (
              <EmptyState
                title="No agent activity yet"
                description="Decision and tool execution events appear here."
              />
            ) : (
              <div className="max-h-64 space-y-2 overflow-y-auto text-xs">
                {overview.activity_timeline.slice(0, 12).map((act, idx) => (
                  <div
                    key={`${act.decision_id}-${act.event_type}-${idx}`}
                    className="flex items-start justify-between gap-2 rounded border border-border/60 bg-muted/10 px-2.5 py-1.5"
                  >
                    <div className="min-w-0">
                      <div className="font-mono font-medium text-foreground">
                        {act.event_type} ({act.decision_id})
                      </div>
                      <div className="truncate text-muted-foreground">{act.detail}</div>
                    </div>
                    <span className="shrink-0 text-[10px] text-muted-foreground">
                      {formatTimestamp(act.timestamp)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
