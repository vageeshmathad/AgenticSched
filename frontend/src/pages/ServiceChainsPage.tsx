import { ArrowRight } from 'lucide-react'
import { useServiceRegistryQuery } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorState, LoadingState } from '@/components/ui/states'

export function ServiceChainsPage() {
  const registryQuery = useServiceRegistryQuery()

  if (registryQuery.isLoading) {
    return <LoadingState label="Loading service-chain blueprints..." />
  }

  if (registryQuery.isError || !registryQuery.data) {
    return (
      <ErrorState
        title="Failed to load service chains"
        message={
          registryQuery.error instanceof Error
            ? registryQuery.error.message
            : 'Unable to reach /api/v1/services/registry'
        }
        onRetry={() => void registryQuery.refetch()}
      />
    )
  }

  const { chains, provenance } = registryQuery.data

  return (
    <div className="space-y-6">
      <PageHeader
        title="Service Chains"
        description="Directed e-commerce request topologies, priority tiers, and SLA targets (deployed in Phase 2)."
        provenance={provenance}
      />

      <div className="grid gap-4 lg:grid-cols-2">
        {chains.map((chain) => (
          <Card key={chain.id}>
            <CardHeader>
              <div>
                <CardTitle>{chain.name}</CardTitle>
                <CardDescription>{chain.notes}</CardDescription>
              </div>
              <div className="flex items-center gap-2">
                <Badge
                  variant={
                    chain.priority_class === 'critical'
                      ? 'danger'
                      : chain.priority_class === 'high'
                        ? 'simulated'
                        : 'default'
                  }
                >
                  {chain.priority_class}
                </Badge>
                <Badge variant="blueprint">
                  {chain.target_sla_ms ? `SLA ${chain.target_sla_ms} ms` : 'Best-effort'}
                </Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex flex-wrap items-center gap-1.5">
                {chain.services.map((svc, idx) => (
                  <div key={`${chain.id}-${svc}`} className="flex items-center gap-1.5">
                    <span className="rounded-md border border-border bg-muted/60 px-2.5 py-1 font-mono text-xs text-foreground">
                      {svc}
                    </span>
                    {idx < chain.services.length - 1 && (
                      <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" />
                    )}
                  </div>
                ))}
              </div>
              {chain.edges.some((e) => e.parallel_group) && (
                <p className="text-[11px] text-sky-400">
                  Parallel fan-out branch: payment (simulated) &amp; shipping execute concurrently before order convergence.
                </p>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
