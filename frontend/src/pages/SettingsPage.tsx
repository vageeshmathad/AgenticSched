import { useEffect, useState, type FormEvent } from 'react'
import { Save } from 'lucide-react'
import { useSettingsQuery, useUpdateSettingsMutation } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { useTheme } from '@/components/ThemeProvider'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorState, LoadingState, SuccessBanner } from '@/components/ui/states'
import type { PlatformSettingsPayload } from '@/types/api'

export function SettingsPage() {
  const settingsQuery = useSettingsQuery()
  const updateMutation = useUpdateSettingsMutation()
  const { setTheme } = useTheme()

  const [form, setForm] = useState<PlatformSettingsPayload | null>(null)
  const [clientError, setClientError] = useState<string | null>(null)
  const [savedFlag, setSavedFlag] = useState(false)

  useEffect(() => {
    if (settingsQuery.data) {
      setForm(settingsQuery.data)
      setTheme(settingsQuery.data.theme_preference)
    }
  }, [settingsQuery.data, setTheme])

  if (settingsQuery.isLoading || !form) {
    return <LoadingState label="Loading persisted platform settings..." />
  }

  if (settingsQuery.isError) {
    return (
      <ErrorState
        title="Failed to load settings"
        message={
          settingsQuery.error instanceof Error
            ? settingsQuery.error.message
            : 'Unable to reach /api/v1/settings'
        }
        onRetry={() => void settingsQuery.refetch()}
      />
    )
  }

  const weightSum =
    form.optimizer_weights.sla +
    form.optimizer_weights.interference +
    form.optimizer_weights.balance +
    form.optimizer_weights.cost +
    form.optimizer_weights.migration

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    setClientError(null)
    setSavedFlag(false)

    if (Math.abs(weightSum - 1.0) > 1e-3) {
      setClientError(
        `Objective weights must sum to 1.00 (currently ${weightSum.toFixed(2)}).`,
      )
      return
    }

    updateMutation.mutate(form, {
      onSuccess: (updated) => {
        setTheme(updated.theme_preference)
        setSavedFlag(true)
      },
    })
  }

  const updateWeight = (
    key: keyof PlatformSettingsPayload['optimizer_weights'],
    raw: string,
  ) => {
    const val = Number.parseFloat(raw)
    setForm((prev) =>
      prev
        ? {
            ...prev,
            optimizer_weights: {
              ...prev.optimizer_weights,
              [key]: Number.isNaN(val) ? 0 : val,
            },
          }
        : prev,
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Platform Settings"
        description="Persisted scheduling guardrails, SLA thresholds, optimizer objective weights, and UI preferences."
        provenance="actual"
      />

      <form onSubmit={handleSubmit} className="space-y-6">
        {savedFlag && <SuccessBanner message="Settings saved to SQLAlchemy database and logged in audit trail." />}
        {(clientError || updateMutation.isError) && (
          <ErrorState
            title="Validation or save error"
            message={
              clientError ??
              (updateMutation.error instanceof Error
                ? updateMutation.error.message
                : 'Failed to save settings')
            }
          />
        )}

        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Control Loop &amp; Guardrails</CardTitle>
                <CardDescription>SLA bounds, agent approval mode, and deferral safety</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">Agent Supervisory Mode</span>
                  <select
                    value={form.agent_mode}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        agent_mode: e.target.value as PlatformSettingsPayload['agent_mode'],
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground"
                  >
                    <option value="approval_required">Approval Required</option>
                    <option value="autonomous">Autonomous</option>
                    <option value="disabled">Disabled</option>
                  </select>
                </label>

                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">LLM Provider</span>
                  <select
                    value={form.llm_provider}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        llm_provider: e.target.value as PlatformSettingsPayload['llm_provider'],
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground"
                  >
                    <option value="rule_fallback">Rule-Based Fallback</option>
                    <option value="openai">OpenAI (via .env)</option>
                    <option value="gemini">Gemini (via .env)</option>
                    <option value="anthropic">Anthropic (via .env)</option>
                    <option value="ollama">Ollama (local)</option>
                  </select>
                </label>

                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">Monitoring Interval (s)</span>
                  <input
                    type="number"
                    min={1}
                    max={300}
                    value={form.monitoring_interval_sec}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        monitoring_interval_sec: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                  />
                </label>

                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">Checkout SLA Target (ms)</span>
                  <input
                    type="number"
                    min={50}
                    max={10000}
                    value={form.checkout_sla_ms}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        checkout_sla_ms: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                  />
                </label>

                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">Max Background Deferral (s)</span>
                  <input
                    type="number"
                    min={10}
                    max={3600}
                    value={form.max_background_deferral_sec}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        max_background_deferral_sec: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                  />
                </label>

                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">Rescheduling Cooldown (s)</span>
                  <input
                    type="number"
                    min={5}
                    max={3600}
                    value={form.rescheduling_cooldown_sec}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        rescheduling_cooldown_sec: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                  />
                </label>

                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">Migration Budget / Cycle</span>
                  <input
                    type="number"
                    min={0}
                    max={20}
                    value={form.migration_budget_per_cycle}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        migration_budget_per_cycle: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
                  />
                </label>

                <label className="space-y-1.5 text-xs">
                  <span className="font-medium text-muted-foreground">Default Theme</span>
                  <select
                    value={form.theme_preference}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        theme_preference: e.target.value as 'dark' | 'light',
                      })
                    }
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground"
                  >
                    <option value="dark">Dark (Enterprise Default)</option>
                    <option value="light">Light</option>
                  </select>
                </label>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Optimizer Objective Weights</CardTitle>
                <CardDescription>
                  F = w1*J_SLA + w2*J_intf + w3*J_bal + w4*J_cost + w5*J_mig (must sum to 1.00)
                </CardDescription>
              </div>
              <span
                className={`font-mono text-xs font-semibold ${
                  Math.abs(weightSum - 1.0) <= 1e-3 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                Sum: {weightSum.toFixed(2)}
              </span>
            </CardHeader>
            <CardContent className="space-y-3">
              {(
                [
                  ['sla', 'w1 — SLA Violation (J_SLA)'],
                  ['interference', 'w2 — Service Interference (J_intf)'],
                  ['balance', 'w3 — Resource Balance (J_bal)'],
                  ['cost', 'w4 — Infrastructure Cost (J_cost)'],
                  ['migration', 'w5 — Migration Penalty (J_mig)'],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="flex items-center justify-between gap-4 text-xs">
                  <span className="text-muted-foreground">{label}</span>
                  <input
                    type="number"
                    step="0.05"
                    min={0}
                    max={1}
                    value={form.optimizer_weights[key]}
                    onChange={(e) => updateWeight(key, e.target.value)}
                    className="w-24 rounded-lg border border-border bg-background px-3 py-1.5 text-right font-mono text-xs text-foreground"
                  />
                </label>
              ))}
            </CardContent>
          </Card>
        </div>

        <div className="flex justify-end">
          <Button type="submit" variant="primary" disabled={updateMutation.isPending}>
            <Save className="h-4 w-4" />
            {updateMutation.isPending ? 'Saving...' : 'Save Platform Settings'}
          </Button>
        </div>
      </form>
    </div>
  )
}
