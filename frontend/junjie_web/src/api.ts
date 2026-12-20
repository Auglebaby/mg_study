import type {
  DashboardConfig,
  DashboardEvaluation,
  DashboardList,
  DashboardRow,
  MetricEvaluation,
  PreviewResult,
  RegistryResponse,
  SummaryResponse,
  WorkspaceSetup,
} from './types'
import {
  demoDashboardData,
  demoDashboards,
  demoMetricSeriesPoint,
  demoRegistry,
  demoWorkspace,
  isDemoMode,
} from '../integration/demo-data.js'

const BASE = '/api/junjie/report'

/** 服务端只接受可编辑字段；保存读回的配置时剥离 schema 版本等只读元数据。 */
export function dashboardPayload(config: DashboardConfig): DashboardConfig {
  return {
    title: config.title.trim(),
    description: config.description.trim(),
    report_type: config.report_type,
    widgets: config.widgets.map((widget) => ({
      widget_id: widget.widget_id,
      title: widget.title.trim(),
      metric_key: widget.metric_key,
      chart_type: widget.chart_type,
      description: widget.description.trim(),
    })),
    filters: ['report_date'],
    refresh_interval_seconds: Math.trunc(config.refresh_interval_seconds),
  }
}

export class ApiError extends Error {
  code: number
  status: number
  data: unknown

  constructor(message: string, code: number, status = 200, data?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.data = data
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT'
  sessionToken?: string | null
  body?: unknown
  signal?: AbortSignal
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const sessionToken = options.sessionToken?.trim()
  if (sessionToken) headers['X-Session-Token'] = sessionToken
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('无法连接报告服务，请确认后端已启动', -1, 0)
  }
  let envelope: { code?: number; message?: string; data?: unknown }
  try {
    envelope = (await response.json()) as typeof envelope
  } catch {
    throw new ApiError('服务返回了无法识别的响应', -2, response.status)
  }
  if (!response.ok || envelope.code !== 0) {
    throw new ApiError(
      envelope.message || `请求失败（HTTP ${response.status}）`,
      typeof envelope.code === 'number' ? envelope.code : -2,
      response.status,
      envelope.data,
    )
  }
  return envelope.data as T
}

export const api = {
  workspace: () => (isDemoMode() ? Promise.resolve(demoWorkspace()) : request<WorkspaceSetup>('/m5-08/workspace')),
  registry: () => (isDemoMode() ? Promise.resolve(demoRegistry()) : request<RegistryResponse>('/m5-08/metrics')),
  dashboards: (sessionToken: string, signal?: AbortSignal) =>
    isDemoMode()
      ? Promise.resolve(demoDashboards()).then((result) => {
          signal?.throwIfAborted()
          return result
        })
      : request<DashboardList>('/m5-08/dashboards?page=1&page_size=100', { sessionToken, signal }),
  dashboardData: (sessionToken: string, dashboardId: number, reportDate: string, signal?: AbortSignal) => {
    if (isDemoMode()) {
      signal?.throwIfAborted()
      const data = demoDashboardData(dashboardId, reportDate)
      if (!data) return Promise.reject(new ApiError('演示看板不存在，请刷新重试', 404, 404))
      return Promise.resolve(data)
    }
    return request<DashboardEvaluation>(
      `/m5-08/dashboards/${dashboardId}/data?report_date=${encodeURIComponent(reportDate)}`,
      { sessionToken, signal },
    )
  },
  metricSeriesPoint: (
    sessionToken: string,
    reportType: string,
    reportDate: string,
    metricKey: string,
    signal?: AbortSignal,
  ) => {
    if (isDemoMode()) {
      signal?.throwIfAborted()
      const data = demoMetricSeriesPoint(reportType, reportDate, metricKey)
      if (!data) return Promise.reject(new ApiError('演示指标不存在', 404, 404))
      return Promise.resolve(data)
    }
    return request<MetricEvaluation>(
      `/m5-08/metrics/evaluate?report_type=${encodeURIComponent(reportType)}&report_date=${encodeURIComponent(reportDate)}&metric_keys=${encodeURIComponent(metricKey)}`,
      { sessionToken, signal },
    )
  },
  previewDashboard: (sessionToken: string, config: DashboardConfig) =>
    isDemoMode()
      ? Promise.reject(new ApiError('答辩演示模式不保存看板，请切换到真实数据后再操作。', 409, 409))
      : request<PreviewResult>('/m5-08/dashboards/preview', { method: 'POST', sessionToken, body: dashboardPayload(config) }),
  createDashboard: (sessionToken: string, config: DashboardConfig) =>
    isDemoMode()
      ? Promise.reject(new ApiError('答辩演示模式不保存看板，请切换到真实数据后再操作。', 409, 409))
      : request<DashboardRow>('/m5-08/dashboards', { method: 'POST', sessionToken, body: dashboardPayload(config) }),
  updateDashboard: (sessionToken: string, dashboardId: number, config: DashboardConfig) =>
    isDemoMode()
      ? Promise.reject(new ApiError('答辩演示模式不保存看板，请切换到真实数据后再操作。', 409, 409))
      : request<DashboardRow>(`/m5-08/dashboards/${dashboardId}`, { method: 'PUT', sessionToken, body: dashboardPayload(config) }),
  summarizeDashboard: (sessionToken: string, dashboardId: number, reportDate: string) =>
    isDemoMode()
      ? Promise.reject(new ApiError('答辩演示模式不调用真实 AI 或外部模型。', 409, 409))
      : request<SummaryResponse>(`/m5-08/dashboards/${dashboardId}/summary`, {
          method: 'POST',
          sessionToken,
          body: { report_date: reportDate },
        }),
}
