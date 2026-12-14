import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ThemeProvider } from '@/components/ThemeProvider'
import { AppShell } from '@/components/layout/AppShell'
import { ClusterPage } from '@/pages/ClusterPage'
import { MicroservicesPage } from '@/pages/MicroservicesPage'
import { OverviewPage } from '@/pages/OverviewPage'
import { PendingEnginePage } from '@/pages/PendingEnginePage'
import { ServiceChainsPage } from '@/pages/ServiceChainsPage'
import { SettingsPage } from '@/pages/SettingsPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
})

export function AppRoutes() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/cluster" element={<ClusterPage />} />
        <Route path="/microservices" element={<MicroservicesPage />} />
        <Route path="/service-chains" element={<ServiceChainsPage />} />
        <Route
          path="/workloads"
          element={
            <PendingEnginePage
              moduleKey="workloads"
              subtitle="Locust and synthetic traffic scenarios for user flows and resource stressors."
            />
          }
        />
        <Route
          path="/monitoring"
          element={
            <PendingEnginePage
              moduleKey="monitoring"
              subtitle="Live Prometheus, cAdvisor, and Node Exporter cluster observability."
            />
          }
        />
        <Route
          path="/interference"
          element={
            <PendingEnginePage
              moduleKey="interference"
              subtitle="Pairwise slowdown matrix (s_ab) and online EWMA co-location interference."
            />
          }
        />
        <Route
          path="/forecasting"
          element={
            <PendingEnginePage
              moduleKey="forecasting"
              subtitle="Arrival rate forecasting using Moving Average, Holt-Winters, and optional neural models."
            />
          }
        />
        <Route
          path="/optimization"
          element={
            <PendingEnginePage
              moduleKey="optimization"
              subtitle="Multi-objective service placement (Greedy, OR-Tools MILP, pymoo NSGA-II)."
            />
          }
        />
        <Route
          path="/agentic-ai"
          element={
            <PendingEnginePage
              moduleKey="agent"
              subtitle="Tool-calling supervisory agent with structured decisions, guardrails, and approval flow."
            />
          }
        />
        <Route
          path="/scheduling"
          element={
            <PendingEnginePage
              moduleKey="scheduling"
              subtitle="Request-level priority queues, checkout protection, and background deferral."
            />
          }
        />
        <Route
          path="/experiments"
          element={
            <PendingEnginePage
              moduleKey="experiments"
              subtitle="Seeded multi-policy benchmarking across standardized e-commerce traffic scenarios."
            />
          }
        />
        <Route
          path="/evaluation"
          element={
            <PendingEnginePage
              moduleKey="evaluation"
              subtitle="Statistical comparisons, confidence intervals, and CSV/JSON research exports."
            />
          }
        />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  )
}
