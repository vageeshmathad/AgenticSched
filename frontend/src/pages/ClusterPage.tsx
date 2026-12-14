import { RefreshCw, ServerOff } from 'lucide-react'
import { useClusterOverviewQuery, useClusterProbeMutation } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState } from '@/components/ui/states'
import { formatTimestamp } from '@/lib/utils'

export function ClusterPage() {
  const clusterQuery = useClusterOverviewQuery()
  const probeMutation = useClusterProbeMutation()

  if (clusterQuery.isLoading) {
    return <LoadingState label="Probing Kubernetes cluster context..." />
  }

  if (clusterQuery.isError || !clusterQuery.data) {
    return (
      <ErrorState
        title="Cluster probe API error"
        message={
          clusterQuery.error instanceof Error
            ? clusterQuery.error.message
            : 'Failed to reach /api/v1/cluster/overview'
        }
        onRetry={() => void clusterQuery.refetch()}
      />
    )
  }

  const cluster = clusterQuery.data

  return (
    <div className="space-y-6">
      <PageHeader
        title="Cluster Management"
        description="Live Kubernetes API reachability, node inventory, and namespace pod inspection."
        provenance={cluster.provenance}
        actions={
          <Button
            variant="primary"
            size="sm"
            onClick={() => probeMutation.mutate()}
            disabled={probeMutation.isPending}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${probeMutation.isPending ? 'animate-spin' : ''}`} />
            {probeMutation.isPending ? 'Probing...' : 'Run Cluster Probe'}
          </Button>
        }
      />

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Kubernetes Context Diagnostics</CardTitle>
            <CardDescription>
              Target context: <span className="font-mono">{cluster.context}</span> · Namespace:{' '}
              <span className="font-mono">{cluster.namespace}</span> · Last checked:{' '}
              {formatTimestamp(cluster.checked_at)}
            </CardDescription>
          </div>
          <Badge variant={cluster.reachable ? 'actual' : 'danger'}>
            {cluster.cluster_status === 'connected' ? 'Connected' : 'Unreachable'}
          </Badge>
        </CardHeader>
        <CardContent>
          <p className="text-xs leading-relaxed text-muted-foreground">{cluster.message}</p>
        </CardContent>
      </Card>

      {!cluster.reachable ? (
        <EmptyState
          icon={<ServerOff className="h-5 w-5" />}
          title="No Kubernetes worker nodes connected"
          description="Cluster nodes and pods are not fabricated when the Kubernetes API is unreachable. Start Docker Desktop and provision the multi-node Kind cluster in Phase 2, then click 'Run Cluster Probe'."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Worker & Control-Plane Nodes ({cluster.node_count})</CardTitle>
                <CardDescription>Live Kubernetes CoreV1Api node inventory</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="pb-2 pr-3 font-medium">Node</th>
                    <th className="pb-2 pr-3 font-medium">Role</th>
                    <th className="pb-2 pr-3 font-medium">CPU</th>
                    <th className="pb-2 pr-3 font-medium">Memory</th>
                    <th className="pb-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {cluster.nodes.map((node) => (
                    <tr key={node.name}>
                      <td className="py-2 pr-3 font-mono">{node.name}</td>
                      <td className="py-2 pr-3">{node.role}</td>
                      <td className="py-2 pr-3 font-mono">{node.cpu_capacity}</td>
                      <td className="py-2 pr-3 font-mono">{node.memory_capacity}</td>
                      <td className="py-2">
                        <Badge variant={node.ready ? 'actual' : 'danger'}>
                          {node.ready ? 'Ready' : 'NotReady'}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Namespace Pods ({cluster.pod_count})</CardTitle>
                <CardDescription>Pods in {cluster.namespace}</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {cluster.pods.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No pods currently deployed in namespace '{cluster.namespace}'.
                </p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="pb-2 pr-3 font-medium">Pod</th>
                      <th className="pb-2 pr-3 font-medium">Node</th>
                      <th className="pb-2 font-medium">Phase</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {cluster.pods.map((pod) => (
                      <tr key={pod.name}>
                        <td className="py-2 pr-3 font-mono">{pod.name}</td>
                        <td className="py-2 pr-3 font-mono text-muted-foreground">
                          {pod.node_name ?? 'unscheduled'}
                        </td>
                        <td className="py-2">
                          <Badge variant={pod.ready ? 'actual' : 'simulated'}>{pod.phase}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
