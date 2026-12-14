import type { ReactNode } from 'react'
import { ProvenanceBadge } from '@/components/ui/badge'
import type { DataProvenance } from '@/types/api'

interface PageHeaderProps {
  title: string
  description: string
  provenance?: DataProvenance
  actions?: ReactNode
}

export function PageHeader({ title, description, provenance, actions }: PageHeaderProps) {
  return (
    <div className="mb-6 flex flex-col gap-4 border-b border-border pb-5 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-xl font-semibold tracking-tight text-foreground">{title}</h1>
          {provenance && <ProvenanceBadge provenance={provenance} />}
        </div>
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  )
}
