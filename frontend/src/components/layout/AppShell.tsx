import { useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { Cpu, Menu, Moon, RefreshCw, Sun, X } from 'lucide-react'
import { useClusterOverviewQuery, useHealthQuery } from '@/api/hooks'
import { useTheme } from '@/components/ThemeProvider'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { NAV_SECTIONS, NAVIGATION_ITEMS } from '@/config/navigation'
import { cn } from '@/lib/utils'

export function AppShell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()
  const queryClient = useQueryClient()
  const { theme, toggleTheme } = useTheme()

  const health = useHealthQuery()
  const cluster = useClusterOverviewQuery()

  const currentNav = NAVIGATION_ITEMS.find((item) => item.path === location.pathname)

  const handleGlobalRefresh = () => {
    void queryClient.invalidateQueries()
  }

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center gap-2.5 border-b border-border px-4">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/15 text-primary ring-1 ring-primary/30">
          <Cpu className="h-4 w-4" />
        </div>
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold tracking-tight text-foreground">
            AgenticSched
          </div>
          <div className="truncate text-[11px] text-muted-foreground">
            Adaptive Chain Control
          </div>
        </div>
      </div>

      <nav aria-label="Primary Navigation" className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        {NAV_SECTIONS.map((section) => {
          const items = NAVIGATION_ITEMS.filter((i) => i.section === section)
          return (
            <div key={section}>
              <div className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                {section}
              </div>
              <ul className="space-y-0.5">
                {items.map((item) => {
                  const Icon = item.icon
                  return (
                    <li key={item.path}>
                      <NavLink
                        to={item.path}
                        end={item.path === '/'}
                        onClick={() => setMobileOpen(false)}
                        className={({ isActive }) =>
                          cn(
                            'flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors',
                            isActive
                              ? 'bg-primary/12 text-foreground ring-1 ring-primary/25'
                              : 'text-muted-foreground hover:bg-muted hover:text-foreground',
                          )
                        }
                      >
                        <span className="flex items-center gap-2.5 truncate">
                          <Icon className="h-4 w-4 shrink-0" />
                          <span className="truncate">{item.label}</span>
                        </span>
                        {item.phaseBadge && (
                          <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                            {item.phaseBadge}
                          </span>
                        )}
                      </NavLink>
                    </li>
                  )
                })}
              </ul>
            </div>
          )
        })}
      </nav>

      <div className="border-t border-border p-3">
        <div className="rounded-lg border border-border bg-muted/40 px-3 py-2.5">
          <div className="flex items-center justify-between text-[11px]">
            <span className="text-muted-foreground">Foundation</span>
            <Badge variant="active">Phase 1</Badge>
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">
            v{health.data?.version ?? '0.1.0'} · Strict Provenance
          </p>
        </div>
      </div>
    </div>
  )

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-border bg-card lg:block">
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 w-64 border-r border-border bg-card">
            <button
              type="button"
              aria-label="Close navigation menu"
              onClick={() => setMobileOpen(false)}
              className="absolute right-3 top-3.5 rounded-md p-1 text-muted-foreground hover:bg-muted"
            >
              <X className="h-4 w-4" />
            </button>
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-border bg-card/90 px-4 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileOpen(true)}
              className="rounded-md border border-border p-1.5 text-muted-foreground hover:bg-muted lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-xs text-muted-foreground truncate">
              <span className="hidden sm:inline">AgenticSched</span>
              <span className="hidden sm:inline">/</span>
              <span className="font-medium text-foreground truncate">
                {currentNav?.label ?? 'Dashboard'}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {health.isError ? (
              <Badge variant="danger">API Offline</Badge>
            ) : health.isLoading ? (
              <Badge variant="unavailable">API Checking...</Badge>
            ) : (
              <Badge variant="actual">API Healthy</Badge>
            )}

            {cluster.data?.reachable ? (
              <Badge variant="actual" className="hidden sm:inline-flex">
                K8s: {cluster.data.node_count} nodes
              </Badge>
            ) : (
              <Badge variant="unavailable" className="hidden sm:inline-flex">
                K8s: Unreachable
              </Badge>
            )}

            <Button
              size="sm"
              variant="ghost"
              aria-label="Refresh control-plane data"
              onClick={handleGlobalRefresh}
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>

            <Button
              size="sm"
              variant="ghost"
              aria-label="Toggle color theme"
              onClick={toggleTheme}
            >
              {theme === 'dark' ? (
                <Sun className="h-3.5 w-3.5" />
              ) : (
                <Moon className="h-3.5 w-3.5" />
              )}
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  )
}
