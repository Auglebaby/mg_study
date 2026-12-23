import type {
  DashboardEvaluation,
  DashboardList,
  MetricEvaluation,
  RegistryResponse,
  WorkspaceSetup,
} from '../src/types'

export const DEMO_MODE_KEY: string
export const DEMO_SEED_KEY: string
export const DEMO_NOTICE: string
export function isDemoMode(): boolean
export function isWorkbenchFullDemo(): boolean
export function setDemoMode(enabled: boolean): void
export function resetDemoSeed(): void
export function demoWorkspace(): WorkspaceSetup
export function demoRegistry(): RegistryResponse
export function demoDashboards(seed?: number): DashboardList
export function demoDashboardData(dashboardId: number, reportDate: string, seed?: number): DashboardEvaluation | null
export function demoMetricSeriesPoint(reportType: string, reportDate: string, metricKey: string, seed?: number): MetricEvaluation | null
