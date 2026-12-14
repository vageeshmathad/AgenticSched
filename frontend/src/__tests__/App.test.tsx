import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '@/App'
import { ThemeProvider } from '@/components/ThemeProvider'
import { NAVIGATION_ITEMS } from '@/config/navigation'

const mockResponses: Record<string, unknown> = {
  '/api/v1/health': {
    status: 'ok',
    service: 'AgenticSched',
    version: '0.1.0',
    environment: 'test',
    timestamp: '2026-12-14T00:00:00Z',
    uptime_seconds: 12.4,
    provenance: 'actual',
  },
  '/api/v1/system/status': {
    app_name: 'AgenticSched',
    version: '0.1.0',
    environment: 'test',
    current_phase: 1,
    uptime_seconds: 12.4,
    database_connected: true,
    kubernetes_reachable: false,
    prometheus_reachable: false,
    llm_provider: 'rule_fallback',
    llm_key_configured: false,
    host_metrics: {
      cpu_percent: 18.2,
      memory_percent: 42.5,
      memory_used_mb: 14000,
      memory_total_mb: 32768,
      cpu_count_logical: 12,
      provenance: 'actual',
    },
    phases: [
      { phase: 0, name: 'Repository Audit', status: 'completed', summary: 'Done' },
      { phase: 1, name: 'Foundation', status: 'in_progress', summary: 'Active' },
    ],
    recent_events: [
      {
        id: 1,
        event_type: 'backend_startup',
        source: 'control_plane',
        severity: 'info',
        message: 'AgenticSched started',
        created_at: '2026-12-14T00:00:00Z',
      },
    ],
    provenance: 'actual',
  },
  '/api/v1/cluster/overview': {
    reachable: false,
    context: 'kind-kind',
    namespace: 'ecommerce',
    cluster_status: 'unreachable',
    message: 'Kubernetes cluster unreachable',
    node_count: 0,
    pod_count: 0,
    nodes: [],
    pods: [],
    checked_at: '2026-12-14T00:00:00Z',
    provenance: 'unavailable',
  },
  '/api/v1/services/registry': {
    deployed_count: 0,
    blueprint_count: 14,
    services: [
      {
        id: 'gateway',
        name: 'API Gateway',
        tier: 'gateway',
        criticality: 'critical',
        chains: ['login', 'checkout'],
        deployed: false,
        target_phase: 2,
        description: 'Ingress gateway',
      },
    ],
    chains: [
      {
        id: 'checkout',
        name: 'Checkout Flow (Critical)',
        priority_class: 'critical',
        target_sla_ms: 600,
        services: ['gateway', 'cart', 'order'],
        edges: [{ from_service: 'gateway', to_service: 'cart', parallel_group: null }],
        notes: 'Highest priority chain',
      },
    ],
    provenance: 'blueprint',
    note: 'Phase 1 blueprint',
  },
  '/api/v1/settings': {
    monitoring_interval_sec: 5,
    agent_mode: 'approval_required',
    llm_provider: 'rule_fallback',
    checkout_sla_ms: 600,
    max_background_deferral_sec: 300,
    rescheduling_cooldown_sec: 30,
    migration_budget_per_cycle: 2,
    theme_preference: 'dark',
    optimizer_weights: {
      sla: 0.35,
      interference: 0.25,
      balance: 0.15,
      cost: 0.15,
      migration: 0.1,
    },
  },
}

function renderAt(path: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

describe('AgenticSched Phase 1 Frontend', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        const match = Object.keys(mockResponses).find((k) => url.endsWith(k))
        if (match) {
          return new Response(JSON.stringify(mockResponses[match]), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        }
        return new Response(
          JSON.stringify({
            module: 'workloads',
            title: 'Workload Generator',
            target_phase: 3,
            status: 'pending_phase',
            data_provenance: 'unavailable',
            message: 'Pending Phase 3',
            planned_capabilities: ['Scenario traffic'],
            items: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }),
    )
  })

  it('registers all 14 navigation sections in the sidebar', () => {
    renderAt('/')
    expect(NAVIGATION_ITEMS).toHaveLength(14)
    for (const item of NAVIGATION_ITEMS) {
      expect(screen.getAllByText(item.label).length).toBeGreaterThan(0)
    }
  })

  it('renders Overview with real status and honest unavailable cluster telemetry', async () => {
    renderAt('/')
    await waitFor(() => {
      expect(screen.getByText('Platform Overview')).toBeInTheDocument()
    })
    expect(screen.getByText('Healthy')).toBeInTheDocument()
    expect(screen.getByText('Connected')).toBeInTheDocument()
    expect(screen.getByText('Unreachable')).toBeInTheDocument()
  })

  it('renders error state gracefully when backend fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('Server error', { status: 500 })),
    )
    renderAt('/')
    await waitFor(() => {
      expect(screen.getByText('Backend control plane unreachable')).toBeInTheDocument()
    })
  })

  it('navigates to Settings and validates weight sum client-side', async () => {
    const user = userEvent.setup()
    renderAt('/settings')
    await waitFor(() => {
      expect(screen.getByText('Platform Settings')).toBeInTheDocument()
    })

    const slaInput = screen.getByLabelText(/w1 — SLA Violation/i)
    await user.clear(slaInput)
    await user.type(slaInput, '0.9')
    await user.click(screen.getByRole('button', { name: /Save Platform Settings/i }))

    expect(screen.getByText(/Objective weights must sum to 1\.00/i)).toBeInTheDocument()
  })

  it.each(NAVIGATION_ITEMS.map((item) => [item.label, item.path]))(
    'renders route %s (%s) without runtime errors',
    async (_label, path) => {
      renderAt(path)
      await waitFor(() => {
        expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
      })
    },
  )
})
