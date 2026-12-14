import type { LucideIcon } from 'lucide-react'
import {
  Activity,
  BarChart3,
  Bot,
  Boxes,
  Cpu,
  FlaskConical,
  Gauge,
  GitFork,
  Layers,
  LayoutDashboard,
  ListOrdered,
  Server,
  Settings,
  TrendingUp,
} from 'lucide-react'

export interface NavItem {
  path: string
  label: string
  section: 'Control Plane' | 'Telemetry & Intelligence' | 'Scheduling & Control' | 'Research & Config'
  icon: LucideIcon
  phaseBadge?: string
}

export const NAVIGATION_ITEMS: NavItem[] = [
  {
    path: '/',
    label: 'Overview',
    section: 'Control Plane',
    icon: LayoutDashboard,
  },
  {
    path: '/cluster',
    label: 'Cluster Management',
    section: 'Control Plane',
    icon: Server,
  },
  {
    path: '/microservices',
    label: 'Microservices',
    section: 'Control Plane',
    icon: Boxes,
    phaseBadge: 'P2',
  },
  {
    path: '/service-chains',
    label: 'Service Chains',
    section: 'Control Plane',
    icon: GitFork,
    phaseBadge: 'P2',
  },
  {
    path: '/workloads',
    label: 'Workloads',
    section: 'Telemetry & Intelligence',
    icon: Gauge,
    phaseBadge: 'P3',
  },
  {
    path: '/monitoring',
    label: 'Live Monitoring',
    section: 'Telemetry & Intelligence',
    icon: Activity,
    phaseBadge: 'P4',
  },
  {
    path: '/interference',
    label: 'Interference Analysis',
    section: 'Telemetry & Intelligence',
    icon: Layers,
    phaseBadge: 'P5',
  },
  {
    path: '/forecasting',
    label: 'Load Forecasting',
    section: 'Telemetry & Intelligence',
    icon: TrendingUp,
    phaseBadge: 'P6',
  },
  {
    path: '/optimization',
    label: 'Optimization Engine',
    section: 'Scheduling & Control',
    icon: Cpu,
    phaseBadge: 'P7',
  },
  {
    path: '/agentic-ai',
    label: 'Agentic AI',
    section: 'Scheduling & Control',
    icon: Bot,
    phaseBadge: 'P8',
  },
  {
    path: '/scheduling',
    label: 'Request Scheduling',
    section: 'Scheduling & Control',
    icon: ListOrdered,
    phaseBadge: 'P9',
  },
  {
    path: '/experiments',
    label: 'Experiments',
    section: 'Research & Config',
    icon: FlaskConical,
    phaseBadge: 'P11',
  },
  {
    path: '/evaluation',
    label: 'Evaluation & Reports',
    section: 'Research & Config',
    icon: BarChart3,
    phaseBadge: 'P11',
  },
  {
    path: '/settings',
    label: 'Settings',
    section: 'Research & Config',
    icon: Settings,
  },
]

export const NAV_SECTIONS: NavItem['section'][] = [
  'Control Plane',
  'Telemetry & Intelligence',
  'Scheduling & Control',
  'Research & Config',
]
