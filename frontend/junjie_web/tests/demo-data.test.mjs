import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  DEMO_MODE_KEY,
  DEMO_NOTICE,
  createDemoReportStore,
  demoDashboardData,
  demoDashboards,
  demoMetricSeriesPoint,
  demoRegistry,
  demoWorkspace,
  isDemoMode,
  resetDemoSeed,
  setDemoMode,
} from '../integration/demo-data.js'

function memoryStorage() {
  const values = new Map()
  return {
    getItem: (key) => (values.has(key) ? values.get(key) : null),
    setItem: (key, value) => values.set(String(key), String(value)),
    removeItem: (key) => values.delete(key),
  }
}

beforeEach(() => {
  vi.stubGlobal('window', { sessionStorage: memoryStorage() })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('答辩演示数据', () => {
  it('默认真实数据，只有显式开启才进入演示，换一批会更新随机种子', () => {
    expect(isDemoMode()).toBe(false)
    expect(window.sessionStorage.getItem(DEMO_MODE_KEY)).toBeNull()
    setDemoMode(true)
    expect(isDemoMode()).toBe(true)
    expect(window.sessionStorage.getItem(DEMO_MODE_KEY)).toBe('1')
    expect(DEMO_NOTICE).toContain('前端随机生成')
    expect(DEMO_NOTICE).toContain('不代表真实经营情况')
    expect(DEMO_NOTICE).toContain('不写入数据库')

    const first = demoDashboardData(9, '2026-11-18').metrics.map((item) => item.value)
    resetDemoSeed()
    const second = demoDashboardData(9, '2026-11-18').metrics.map((item) => item.value)
    expect(second).not.toEqual(first)

    setDemoMode(false)
    expect(isDemoMode()).toBe(false)
    expect(window.sessionStorage.getItem(DEMO_MODE_KEY)).toBe('0')
    // 异常/不可用的会话存储不能把真实入口悄悄降级成随机数据。
    vi.stubGlobal('window', { sessionStorage: { getItem() { throw new Error('storage denied') } } })
    expect(isDemoMode()).toBe(false)
  })

  it('注册表和四个看板沿用真实接口结构，并明确标注演示口径', () => {
    const registry = demoRegistry()
    expect(registry.total).toBe(45)
    expect(new Set(registry.metrics.map((item) => `${item.report_type}:${item.metric_key}`)).size).toBe(45)
    expect(registry.metrics.every((item) => item.sql_template.includes('答辩演示数据：不执行 SQL'))).toBe(true)

    const dashboards = demoDashboards()
    expect(dashboards.items.map((item) => item.id)).toEqual([9, 10, 11, 12])
    expect(new Set(dashboards.items.map((item) => item.report_type))).toEqual(
      new Set(['customer_ops', 'weekly_summary', 'complaint_weekly', 'psych_weekly']),
    )
    expect(dashboards.viewer.role_code).toBe('admin')
    expect(dashboards.demo).toBe(true)
    expect(demoWorkspace().report_types.length).toBeGreaterThanOrEqual(4)
  })

  it('同一随机种子下的指标与趋势稳定，不同种子会变化', () => {
    const first = demoDashboardData(9, '2026-11-18', 42)
    const repeated = demoDashboardData(9, '2026-11-18', 42)
    const other = demoDashboardData(9, '2026-11-18', 43)
    expect(first).toMatchObject({ dashboard: { id: 9 }, report_date: '2026-11-18', demo: true, demo_seed: 42 })
    expect(first.dashboard.title).toBe('全域客户经营月报')
    expect(first.metrics).toHaveLength(first.dashboard.widgets.length)
    expect(first.metrics.map((item) => item.value)).toEqual(repeated.metrics.map((item) => item.value))
    expect(first.metrics.map((item) => item.value)).not.toEqual(other.metrics.map((item) => item.value))
    expect(first.metrics.every((item) => item.value === null || Number.isFinite(item.value))).toBe(true)

    const widget = first.dashboard.widgets.find((item) => item.chart_type === 'line')
    expect(widget).toBeTruthy()
    const series = demoMetricSeriesPoint(first.dashboard.report_type, '2026-11-18', widget.metric_key, 42)
    expect(series.metrics).toHaveLength(1)
    expect(series.metrics[0].metric_key).toBe(widget.metric_key)
    expect(series.metrics[0].value).toEqual(first.metrics.find((item) => item.widget_id === widget.widget_id).value)
    expect(demoMetricSeriesPoint('customer_ops', '2026-11-18', 'not_registered')).toBeNull()
  })

  it('内存报告中心覆盖各类状态、无数字文本和 HTML 预览', () => {
    const store = createDemoReportStore(42)
    const page = store.listReports('page=1&page_size=10')
    expect(page).toMatchObject({ page: 1, page_size: 10 })
    expect(page.items).toHaveLength(10)
    expect(page.total).toBeGreaterThan(30)
    expect(new Set(page.items.map((item) => item.stage)).size).toBeGreaterThan(2)

    const drafts = store.listReports('page=1&page_size=50&is_formal=0')
    expect(drafts.items.every((item) => !item.is_formal)).toBe(true)
    expect(drafts.items.some((item) => item.stage === 'generating')).toBe(true)
    expect(drafts.items.some((item) => item.stage === 'failed')).toBe(true)
    const draft = drafts.items.find((item) => item.stage === 'draft')
    expect(draft.report_content.summary).toBeTruthy()
    expect(draft.report_content.demo).toBe(true)
    expect(draft.report_html).toContain('<')
    expect(draft.report_html).not.toMatch(/<script\b/i)
  })

  it('演示确认、重跑、调度启停与立即执行仅修改当前内存状态', () => {
    const store = createDemoReportStore(42)
    const drafts = store.listReports('page=1&page_size=50&is_formal=0').items
    const draft = drafts.find((item) => item.stage === 'draft')
    const updated = store.confirmReport(draft.id)
    expect(updated).toMatchObject({ id: draft.id, stage: 'formal', is_formal: 1, is_current: 1 })
    expect(updated.version_no).toBeGreaterThan(draft.version_no ?? 0)

    const historical = store.listReports('page=1&page_size=50&is_formal=1&is_current=1').items
    const formal = historical.find((item) => item.report_type === draft.report_type)
    const rerun = store.rerunReport(formal.id)
    expect(rerun.id).not.toBe(formal.id)
    expect(rerun).toMatchObject({ stage: 'draft', is_formal: 0 })
    expect(store.getReport(rerun.id).id).toBe(rerun.id)

    const schedules = store.listSchedules()
    expect(schedules.items).toHaveLength(8)
    const toggled = store.toggleSchedule(schedules.items[0].id, 0)
    expect(toggled.status).toBe(0)
    expect(store.listSchedules().items.find((item) => item.id === toggled.id).status).toBe(0)

    const runnable = schedules.items.find((item) => item.report_type === 'daily_summary' && !item.department_scope)
    const ran = store.runSchedule(runnable.id)
    expect(ran).toMatchObject({ stage: 'formal', is_formal: 1, is_current: 1, report_type: 'daily_summary' })
    expect(store.getReport(ran.id).id).toBe(ran.id)
    expect(store.listSchedules().items.find((item) => item.id === runnable.id).last_run_time).toBeTruthy()
    expect(createDemoReportStore().listReports('page=1&page_size=50&is_formal=0').items.some((item) => item.id === ran.id)).toBe(false)
  })

  it('AI 草稿演示成功只保存非正式内存草稿，并保留生成与审计记录', () => {
    const store = createDemoReportStore(42)
    const before = store.listReports('page=1&page_size=50').total
    const { report, ai_run: aiRun } = store.generateAiDraft({
      report_type: 'customer_ops',
      report_date: '2026-11-18',
      outcome: 'approved',
    })
    expect(report).toMatchObject({
      report_type: 'customer_ops',
      trigger_source: 'ai_draft',
      stage: 'draft',
      status: 'completed',
      is_formal: 0,
      is_current: 0,
      version_no: 0,
      demo: true,
      ai_demo: true,
    })
    expect(report.permissions).toEqual({ can_view: true, can_export: false, can_confirm: false, can_rerun: false })
    expect(report.report_title).toContain('AI 草稿')
    expect(report.report_content.summary).toContain('演示 AI 草稿')
    expect(report.report_content.ai_run).toEqual(aiRun)
    expect(report.report_html).toContain('答辩演示数据')
    expect(report.report_html).not.toMatch(/<script\b/i)
    expect(aiRun.audit).toMatchObject({ audit_status: 'approved', risk_level: 'low' })
    expect(aiRun.validation).toMatchObject({ passed: true, numeric_claims: 'not_separately_verified' })
    expect(store.listReports('page=1&page_size=50').total).toBe(before + 1)
    const saved = store.getReport(report.id)
    expect(saved).toEqual(report)
    expect(createDemoReportStore(42).listReports('page=1&page_size=50').total).toBe(before)
  })

  it('演示审计未通过或输入非法时不新增报告，并保留结构化失败原因', () => {
    const store = createDemoReportStore(42)
    const before = store.listReports('page=1&page_size=50').total
    let blocked
    try {
      store.generateAiDraft({ report_type: 'weekly_summary', report_date: '2026-11-08', outcome: 'audit_pending' })
    } catch (error) {
      blocked = error
    }
    expect(blocked).toBeTruthy()
    expect(blocked.code).toBe(4003)
    expect(blocked.data).toMatchObject({ draft_saved: false, ai_verified: true })
    expect(blocked.data.audit.audit_status).toBe('pending')
    expect(blocked.data.ai_run.validation.passed).toBe(true)
    expect(blocked.data.ai_run.audit.audit_model).toContain('同')
    expect(store.listReports('page=1&page_size=50').total).toBe(before)

    expect(() => store.generateAiDraft({ report_type: 'psych_weekly', report_date: '2026-11-08' })).toThrow(/四类通用报告/)
    expect(() => store.generateAiDraft({ report_type: 'daily_summary', report_date: '2026-02-30' })).toThrow(/有效的观察日/)
    expect(store.listReports('page=1&page_size=50').total).toBe(before)
  })
})
