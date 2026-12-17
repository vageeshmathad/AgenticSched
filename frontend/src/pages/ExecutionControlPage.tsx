import { useMemo, useState } from 'react'
import {
  Activity,
  CheckCircle2,
  History,
  KeyRound,
  Play,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  XCircle,
} from 'lucide-react'
import {
  useCreateExecutionPlanMutation,
  useDecideRollbackMutation,
  useExecuteApprovedPlanMutation,
  useExecutionOverviewQuery,
  useProposeRollbackMutation,
  useReviewExecutionPlanMutation,
} from '@/api/hooks'
import { MetricCard } from '@/components/MetricCard'
import { PageHeader } from '@/components/PageHeader'
import { Badge, ProvenanceBadge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorState, LoadingState } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'

export function ExecutionControlPage() {
  const { data, isLoading, error, refetch } = useExecutionOverviewQuery()
  const createPlan = useCreateExecutionPlanMutation()
  const reviewPlan = useReviewExecutionPlanMutation()
  const executePlan = useExecuteApprovedPlanMutation()
  const proposeRollback = useProposeRollbackMutation()
  const decideRollback = useDecideRollbackMutation()

  const [bearerToken, setBearerToken] = useState('')
  const [recId, setRecId] = useState('')
  const [targetDep, setTargetDep] = useState('recommendation')
  const [proposedReplicas, setProposedReplicas] = useState<string>('2')
  const [reviewComment, setReviewComment] = useState('')
  const [rollbackReason, setRollbackReason] = useState('Restore previous baseline replicas')
  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null)

  const selectedPlan = useMemo(() => {
    if (!data?.plans?.length) return null
    if (selectedPlanId) {
      return data.plans.find((p) => p.id === selectedPlanId) ?? data.plans[0]
    }
    return data.plans[0]
  }, [data?.plans, selectedPlanId])

  if (isLoading && !data) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Execution Control Center"
          description="Human-approved, 16-point validated Kubernetes Deployment scaling and rollback."
        />
        <LoadingState label="Loading Execution Control Center..." />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Execution Control Center"
          description="Human-approved, 16-point validated Kubernetes Deployment scaling and rollback."
        />
        <ErrorState
          message={error instanceof Error ? error.message : 'Unable to reach execution API.'}
          onRetry={() => void refetch()}
        />
      </div>
    )
  }

  const r = data.readiness

  return (
    <div className="space-y-6">
      <PageHeader
        title="Execution Control Center"
        description="Allowlisted Kubernetes Deployment scaling, rollout verification, and audited rollback bound to SHA-256 plan hashes and HS256 JWT RBAC."
        provenance={r.provenance}
        actions={
          <Badge variant={r.kubernetes_reachable ? 'actual' : 'danger'}>
            {r.kubernetes_reachable
              ? `Controller ${r.controller_status}`
              : 'Kubernetes Unreachable'}
          </Badge>
        }
      />

      {/* A. Execution Overview */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <MetricCard
          label="Controller Status"
          value={r.controller_status.toUpperCase()}
          subtext={r.kubernetes_reachable ? 'Live Kind API connected' : 'Cluster offline'}
          icon={<ShieldCheck className="h-4 w-4" />}
          tone={r.kubernetes_reachable ? 'good' : 'bad'}
        />
        <MetricCard
          label="Pending Approvals"
          value={String(r.pending_approvals)}
          subtext="Awaiting operator/admin JWT"
          icon={<KeyRound className="h-4 w-4" />}
          tone={r.pending_approvals > 0 ? 'warn' : 'default'}
        />
        <MetricCard
          label="Active Executions"
          value={String(r.active_executions)}
          subtext={`Max concurrent: ${r.policy.max_concurrent_executions}`}
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="Succeeded / Rolled Back"
          value={`${r.succeeded_executions} / ${r.rolled_back_executions}`}
          subtext="Confirmed by live K8s state"
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="good"
        />
        <MetricCard
          label="Failed Operations"
          value={String(r.failed_executions)}
          subtext="Blocked or rollout timed out"
          icon={<ShieldAlert className="h-4 w-4" />}
          tone={r.failed_executions > 0 ? 'bad' : 'good'}
        />
      </div>

      {/* Operator JWT + Plan Creation */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Create Execution Plan &amp; RBAC Token</CardTitle>
            <CardDescription>
              Convert an approved supervisor recommendation into a SHA-256 hashed execution plan
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div>
              <label htmlFor="exec-jwt" className="mb-1 block text-muted-foreground">
                Operator / Admin Bearer JWT
              </label>
              <input
                id="exec-jwt"
                type="password"
                placeholder="Paste HS256 Bearer JWT (required for plan/approve/execute)"
                value={bearerToken}
                onChange={(e) => setBearerToken(e.target.value)}
                className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="exec-rec-id" className="mb-1 block text-muted-foreground">
                  Approved Recommendation ID
                </label>
                <input
                  id="exec-rec-id"
                  type="text"
                  placeholder="rec-..."
                  value={recId}
                  onChange={(e) => setRecId(e.target.value)}
                  className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
                />
              </div>
              <div>
                <label htmlFor="exec-dep" className="mb-1 block text-muted-foreground">
                  Allowlisted Deployment
                </label>
                <select
                  id="exec-dep"
                  value={targetDep}
                  onChange={(e) => setTargetDep(e.target.value)}
                  className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
                >
                  {r.policy.allowed_deployments.map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="exec-rep" className="mb-1 block text-muted-foreground">
                Proposed Replicas ({r.policy.min_replicas}..{r.policy.max_replicas})
              </label>
              <input
                id="exec-rep"
                type="number"
                min={r.policy.min_replicas}
                max={r.policy.max_replicas}
                value={proposedReplicas}
                onChange={(e) => setProposedReplicas(e.target.value)}
                className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
              />
            </div>

            <Button
              type="button"
              onClick={() =>
                createPlan.mutate({
                  payload: {
                    recommendation_id: recId.trim(),
                    target_namespace: 'ecommerce',
                    target_deployment: targetDep,
                    proposed_replicas: proposedReplicas ? Number(proposedReplicas) : null,
                  },
                  bearerToken,
                })
              }
              disabled={createPlan.isPending || !recId.trim()}
              className="w-full"
            >
              {createPlan.isPending ? 'Validating & Creating Plan...' : 'Create Execution Plan'}
            </Button>

            {createPlan.error && (
              <p className="text-rose-400">
                {createPlan.error instanceof Error
                  ? createPlan.error.message
                  : 'Plan creation blocked.'}
              </p>
            )}

            <div className="mt-3 rounded border border-border bg-muted/20 p-2.5">
              <div className="mb-1.5 text-muted-foreground">
                Execution Plans ({data.plans.length})
              </div>
              <div className="max-h-48 space-y-1 overflow-y-auto">
                {data.plans.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setSelectedPlanId(p.id)}
                    className={`flex w-full items-center justify-between rounded px-2 py-1 text-left transition ${
                      selectedPlan?.id === p.id
                        ? 'bg-primary/20 text-foreground'
                        : 'text-muted-foreground hover:bg-muted/40'
                    }`}
                  >
                    <span className="font-mono text-[11px]">
                      {p.id} · {p.target_deployment} ({p.current_replicas}→{p.proposed_replicas})
                    </span>
                    <Badge
                      variant={
                        p.status === 'succeeded' || p.status === 'approved'
                          ? 'actual'
                          : p.status === 'failed' || p.status === 'rejected'
                            ? 'danger'
                            : 'synthetic'
                      }
                    >
                      {p.status}
                    </Badge>
                  </button>
                ))}
                {data.plans.length === 0 && (
                  <p className="text-muted-foreground">No execution plans created yet.</p>
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        {/* B. Execution Plan Explorer & C. Approval Workspace */}
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle>Execution Plan Explorer &amp; Approval Workspace</CardTitle>
            <CardDescription>
              16-point pre-execution validation, SHA-256 hash binding &amp; operator execution
            </CardDescription>
          </CardHeader>
          <CardContent>
            {selectedPlan ? (
              <div className="space-y-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-muted/20 p-2.5">
                  <div>
                    <span className="font-mono text-foreground">{selectedPlan.id}</span>
                    <span className="ml-2 text-muted-foreground">
                      {selectedPlan.target_namespace}/{selectedPlan.target_deployment} ·{' '}
                      {selectedPlan.current_replicas} → {selectedPlan.proposed_replicas} replicas
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={selectedPlan.validation_passed ? 'actual' : 'danger'}>
                      {selectedPlan.validation_passed ? '16/16 Validated' : 'Validation Blocked'}
                    </Badge>
                    <Badge variant="active">{selectedPlan.status}</Badge>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div className="rounded border border-border bg-muted/10 p-2">
                    <span className="text-muted-foreground">Plan Hash:</span>{' '}
                    <span className="font-mono">{selectedPlan.plan_hash.slice(0, 16)}...</span>
                  </div>
                  <div className="rounded border border-border bg-muted/10 p-2">
                    <span className="text-muted-foreground">Risk / Rev:</span>{' '}
                    <span className="font-medium capitalize">
                      {selectedPlan.risk_classification}
                    </span>{' '}
                    (rev {selectedPlan.current_revision})
                  </div>
                </div>

                <div className="max-h-40 space-y-1 overflow-y-auto rounded border border-border p-2">
                  {selectedPlan.validations.map((v, idx) => (
                    <div key={`${v.check_name}-${idx}`} className="flex items-start gap-2">
                      {v.passed ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                      ) : (
                        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                      )}
                      <div>
                        <span className="font-mono font-medium">{v.check_name}:</span>{' '}
                        <span className="text-muted-foreground">{v.detail}</span>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="text"
                    placeholder="Approval / rejection comment"
                    value={reviewComment}
                    onChange={(e) => setReviewComment(e.target.value)}
                    className="flex-1 rounded border border-border bg-background px-2.5 py-1.5 text-foreground"
                  />
                  <Button
                    type="button"
                    size="sm"
                    onClick={() =>
                      reviewPlan.mutate({
                        planId: selectedPlan.id,
                        action: 'approve',
                        comment: reviewComment,
                        bearerToken,
                      })
                    }
                    disabled={reviewPlan.isPending}
                  >
                    <ThumbsUp className="mr-1 h-3.5 w-3.5" /> Approve Plan
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      reviewPlan.mutate({
                        planId: selectedPlan.id,
                        action: 'reject',
                        comment: reviewComment,
                        bearerToken,
                      })
                    }
                    disabled={reviewPlan.isPending}
                  >
                    <ThumbsDown className="mr-1 h-3.5 w-3.5" /> Reject
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    onClick={() =>
                      executePlan.mutate({
                        planId: selectedPlan.id,
                        bearerToken,
                      })
                    }
                    disabled={executePlan.isPending || selectedPlan.status !== 'approved'}
                  >
                    <Play className="mr-1 h-3.5 w-3.5" /> Execute Approved Plan
                  </Button>
                </div>

                {(reviewPlan.error || executePlan.error) && (
                  <p className="text-rose-400">
                    {((reviewPlan.error || executePlan.error) as Error).message}
                  </p>
                )}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                Select or create an execution plan to inspect its 16 validation checks and
                approve/execute.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* D. Execution Timeline & E. Rollback Workspace */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-6">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Execution Runs &amp; Rollout Confirmation</CardTitle>
              <CardDescription>
                Live Kubernetes scale progress, generation match &amp; pod readiness
              </CardDescription>
            </div>
            <ProvenanceBadge provenance={r.provenance} />
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {data.runs.map((run) => (
              <div key={run.id} className="rounded border border-border bg-muted/15 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-medium">
                    {run.id} · {run.plan_id}
                  </span>
                  <Badge
                    variant={
                      run.status === 'succeeded'
                        ? 'actual'
                        : run.status === 'failed'
                          ? 'danger'
                          : 'synthetic'
                    }
                  >
                    {run.status}
                  </Badge>
                </div>
                <div className="mt-1 text-muted-foreground">
                  Actor: {run.actor_id} ({run.actor_role}) · Started:{' '}
                  {formatTimestamp(run.started_at)}
                </div>
                <div className="mt-2 flex items-center gap-2">
                  <input
                    type="text"
                    value={rollbackReason}
                    onChange={(e) => setRollbackReason(e.target.value)}
                    className="flex-1 rounded border border-border bg-background px-2 py-1 text-[11px]"
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      proposeRollback.mutate({
                        runId: run.id,
                        reason: rollbackReason,
                        bearerToken,
                      })
                    }
                    disabled={proposeRollback.isPending}
                  >
                    <RotateCcw className="mr-1 h-3 w-3" /> Propose Rollback
                  </Button>
                </div>
              </div>
            ))}
            {data.runs.length === 0 && (
              <p className="text-muted-foreground">No execution runs recorded yet.</p>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle>Rollback Workspace</CardTitle>
            <CardDescription>
              Authorized restoration to recorded prior replica &amp; revision configurations
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {data.rollbacks.map((rb) => (
              <div key={rb.id} className="rounded border border-border bg-muted/15 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-medium">
                    {rb.id} · {rb.target_deployment} ({rb.current_replicas}→{rb.previous_replicas})
                  </span>
                  <Badge variant={rb.status === 'succeeded' ? 'actual' : 'synthetic'}>
                    {rb.status}
                  </Badge>
                </div>
                <p className="mt-1 text-muted-foreground">{rb.detail}</p>
                {rb.status === 'awaiting_approval' && (
                  <div className="mt-2 flex gap-2">
                    <Button
                      type="button"
                      size="sm"
                      onClick={() =>
                        decideRollback.mutate({
                          rollbackId: rb.id,
                          action: 'approve',
                          comment: 'Approved rollback',
                          bearerToken,
                        })
                      }
                    >
                      Approve &amp; Execute Rollback
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        decideRollback.mutate({
                          rollbackId: rb.id,
                          action: 'reject',
                          comment: 'Rejected',
                          bearerToken,
                        })
                      }
                    >
                      Reject
                    </Button>
                  </div>
                )}
              </div>
            ))}
            {data.rollbacks.length === 0 && (
              <p className="text-muted-foreground">No rollback requests proposed yet.</p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* F. Audit Explorer */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>Immutable Execution Audit Trail</CardTitle>
            <CardDescription>
              Authenticated actor, action, target deployment, and enforcement outcome
            </CardDescription>
          </div>
          <History className="h-4 w-4 text-cyan-400" />
        </CardHeader>
        <CardContent>
          {data.audits.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-3">Actor</th>
                    <th className="py-2 pr-3">Action</th>
                    <th className="py-2 pr-3">Target</th>
                    <th className="py-2 pr-3">Outcome</th>
                    <th className="py-2 pr-3">Detail</th>
                    <th className="py-2">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {data.audits.map((a) => (
                    <tr key={a.id}>
                      <td className="py-2 pr-3 font-mono">
                        {a.actor_id} ({a.actor_role})
                      </td>
                      <td className="py-2 pr-3">{a.action}</td>
                      <td className="py-2 pr-3 font-mono">{a.target}</td>
                      <td className="py-2 pr-3">
                        <Badge variant={a.outcome === 'ok' ? 'actual' : 'danger'}>
                          {a.outcome}
                        </Badge>
                      </td>
                      <td className="py-2 pr-3 text-muted-foreground">{a.detail}</td>
                      <td className="py-2 font-mono">{formatTimestamp(a.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">No execution audit events yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
