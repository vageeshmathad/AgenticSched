import { CheckCircle2, Layers } from 'lucide-react'
import { useModuleStatusQuery } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState } from '@/components/ui/states'

export function PendingEnginePage({
  moduleKey,
  subtitle,
}: {
  moduleKey: string
  subtitle: string
}) {
  const query = useModuleStatusQuery(moduleKey)

  if (query.isLoading) {
    return <LoadingState label={`Checking ${moduleKey} engine readiness...`} />
  }

  if (query.isError || !query.data) {
    return (
      <ErrorState
        title={`Failed to load ${moduleKey} status`}
        message={
          query.error instanceof Error
            ? query.error.message
            : `Unable to reach /api/v1/${moduleKey}/status`
        }
        onRetry={() => void query.refetch()}
      />
    )
  }

  const mod = query.data

  return (
    <div className="space-y-6">
      <PageHeader
        title={mod.title}
        description={subtitle}
        provenance={mod.data_provenance}
        actions={<Badge variant="blueprint">Scheduled: Phase {mod.target_phase}</Badge>}
      />

      <EmptyState
        icon={<Layers className="h-5 w-5" />}
        title={`${mod.title} activates in Phase ${mod.target_phase}`}
        description={mod.message}
      />

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Phase {mod.target_phase} Implementation Contract</CardTitle>
            <CardDescription>
              Verified backend endpoint: <span className="font-mono">/api/v1/{mod.module}/status</span>
            </CardDescription>
          </div>
          <Badge variant="unavailable">Pending Phase {mod.target_phase}</Badge>
        </CardHeader>
        <CardContent>
          <ul className="space-y-2.5">
            {mod.planned_capabilities.map((cap) => (
              <li key={cap} className="flex items-start gap-2.5 text-xs text-muted-foreground">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                <span>{cap}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
