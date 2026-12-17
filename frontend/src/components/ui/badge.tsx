import type { HTMLAttributes } from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'
import type { DataProvenance } from '@/types/api'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium tracking-tight',
  {
    variants: {
      variant: {
        default: 'border-border bg-muted text-foreground',
        actual: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400',
        simulated: 'border-amber-500/30 bg-amber-500/10 text-amber-400',
        synthetic: 'border-purple-500/30 bg-purple-500/10 text-purple-400',
        blueprint: 'border-sky-500/30 bg-sky-500/10 text-sky-400',
        unavailable: 'border-slate-500/30 bg-slate-500/10 text-slate-400',
        danger: 'border-rose-500/30 bg-rose-500/10 text-rose-400',
        active: 'border-blue-500/30 bg-blue-500/10 text-blue-400',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
)

interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}

const provenanceLabels: Record<DataProvenance, string> = {
  actual: 'Actual Telemetry',
  simulated: 'Simulated',
  synthetic: 'Synthetic',
  blueprint: 'Registered Topology',
  unavailable: 'Unavailable',
}

export function ProvenanceBadge({ provenance }: { provenance: DataProvenance }) {
  return <Badge variant={provenance}>{provenanceLabels[provenance]}</Badge>
}
