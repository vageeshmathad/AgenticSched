import type { ReactNode } from 'react'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'

interface MetricCardProps {
  label: string
  value: string | number
  subtext?: string
  icon?: ReactNode
  tone?: 'default' | 'good' | 'warn' | 'bad'
}

export function MetricCard({
  label,
  value,
  subtext,
  icon,
  tone = 'default',
}: MetricCardProps) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-medium text-muted-foreground">{label}</span>
          {icon && <span className="text-muted-foreground">{icon}</span>}
        </div>
        <div
          className={cn(
            'mt-2 text-2xl font-semibold tracking-tight tabular-nums',
            tone === 'good' && 'text-emerald-400',
            tone === 'warn' && 'text-amber-400',
            tone === 'bad' && 'text-rose-400',
            tone === 'default' && 'text-foreground',
          )}
        >
          {value}
        </div>
        {subtext && <p className="mt-1 text-xs text-muted-foreground">{subtext}</p>}
      </CardContent>
    </Card>
  )
}
