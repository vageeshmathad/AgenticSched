import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ThemeProvider } from '@/components/ThemeProvider'
import { AppShell } from '@/components/layout/AppShell'
import { AgenticAiPage } from '@/pages/AgenticAiPage'
import { ClusterPage } from '@/pages/ClusterPage'
import { ExecutionControlPage } from '@/pages/ExecutionControlPage'
import { ForecastingPage } from '@/pages/ForecastingPage'
import { InterferencePage } from '@/pages/InterferencePage'
import { MicroservicesPage } from '@/pages/MicroservicesPage'
import { MonitoringPage } from '@/pages/MonitoringPage'
import { OptimizationPage } from '@/pages/OptimizationPage'
import { OverviewPage } from '@/pages/OverviewPage'
import { PendingEnginePage } from '@/pages/PendingEnginePage'
import { RequestSchedulingPage } from '@/pages/RequestSchedulingPage'
import { ServiceChainsPage } from '@/pages/ServiceChainsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { WorkloadsPage } from '@/pages/WorkloadsPage'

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
        <Route path="/workloads" element={<WorkloadsPage />} />
        <Route path="/monitoring" element={<MonitoringPage />} />
        <Route path="/interference" element={<InterferencePage />} />
        <Route path="/forecasting" element={<ForecastingPage />} />
        <Route path="/optimization" element={<OptimizationPage />} />
        <Route path="/agentic-ai" element={<AgenticAiPage />} />
        <Route path="/scheduling" element={<RequestSchedulingPage />} />
        <Route path="/execution" element={<ExecutionControlPage />} />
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
