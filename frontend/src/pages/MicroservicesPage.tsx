import { useState } from 'react'
import { useServiceRegistryQuery } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorState, LoadingState } from '@/components/ui/states'

export function MicroservicesPage() {
  const registryQuery = useServiceRegistryQuery()
  const [tierFilter, setTierFilter] = useState<string>('all')

  if (registryQuery.isLoading) {
    return <LoadingState label="Loading microservice registry..." />
  }

  if (registryQuery.isError || !registryQuery.data) {
    return (
      <ErrorState
        title="Failed to load service registry"
        message={
          registryQuery.error instanceof Error
            ? registryQuery.error.message
            : 'Unable to reach /api/v1/services/registry'
        }
        onRetry={() => void registryQuery.refetch()}
      />
    )
  }

  const data = registryQuery.data
  const filtered =
    tierFilter === 'all'
      ? data.services
      : data.services.filter((svc) => svc.tier === tierFilter)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Microservices Registry"
        description={data.note}
        provenance={data.provenance}
      />

      <div className="flex flex-wrap items-center gap-2">
        {['all', 'gateway', 'core', 'critical', 'background'].map((tier) => (
          <button
            key={tier}
            type="button"
            onClick={() => setTierFilter(tier)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium capitalize transition-colors cursor-pointer ${
              tierFilter === tier
                ? 'border-primary bg-primary/15 text-foreground'
                : 'border-border bg-card text-muted-foreground hover:bg-muted'
            }`}
          >
            {tier}
          </button>
        ))}
      </div>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>
              Registered Services ({filtered.length} shown · {data.deployed_count} deployed)
            </CardTitle>
            <CardDescription>
              All 14 e-commerce microservices planned for Phase 2 Kubernetes deployment.
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="pb-2.5 pr-4 font-medium">Service</th>
                <th className="pb-2.5 pr-4 font-medium">Tier</th>
                <th className="pb-2.5 pr-4 font-medium">Criticality</th>
                <th className="pb-2.5 pr-4 font-medium">Chains</th>
                <th className="pb-2.5 pr-4 font-medium">Deployment</th>
                <th className="pb-2.5 font-medium">Responsibility</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((svc) => (
                <tr key={svc.id}>
                  <td className="py-3 pr-4">
                    <div className="font-medium text-foreground">{svc.name}</div>
                    <div className="font-mono text-[11px] text-muted-foreground">{svc.id}</div>
                  </td>
                  <td className="py-3 pr-4 capitalize text-muted-foreground">{svc.tier}</td>
                  <td className="py-3 pr-4">
                    <Badge
                      variant={
                        svc.criticality === 'critical'
                          ? 'danger'
                          : svc.criticality === 'high'
                            ? 'simulated'
                            : svc.criticality === 'deferrable'
                              ? 'unavailable'
                              : 'default'
                      }
                    >
                      {svc.criticality}
                    </Badge>
                  </td>
                  <td className="py-3 pr-4">
                    <div className="flex flex-wrap gap-1">
                      {svc.chains.map((ch) => (
                        <span
                          key={ch}
                          className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                        >
                          {ch}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="py-3 pr-4 whitespace-nowrap">
                    <Badge variant={svc.deployed ? 'actual' : 'blueprint'}>
                      {svc.deployed ? 'Deployed' : `Pending P${svc.target_phase}`}
                    </Badge>
                  </td>
                  <td className="py-3 text-muted-foreground">{svc.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  )
}
