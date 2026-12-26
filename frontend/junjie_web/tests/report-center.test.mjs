import { describe, expect, it } from 'vitest'
import {
  AI_DRAFT_TYPES,
  REPORT_TYPES,
  aiFailureDetails,
  aiRunFromReport,
  auditStatusLabel,
  canManageReports,
  cleanText,
  describeCron,
  filenameFromDisposition,
  formatWhen,
  isScheduleRunnable,
  isAiDraftReport,
  recipientsLabel,
  reportDisplayTitle,
  reportPeriod,
  scheduleTitle,
  stageLabel,
  stageOf,
  typeLabel,
  validateAiDraftDate,
} from '../integration/report-center.js'

describe('俊杰报告中心纯函数', () => {
  it('识别已知报告类型，并为应急标识生成安全标题', () => {
    expect(REPORT_TYPES.daily_summary).toBe('员工日报汇总')
    expect(typeLabel('customer_ops')).toBe('客户经营分析')
    expect(typeLabel('unknown_type')).toBe('unknown_type')
    expect(reportDisplayTitle({ id: 8, report_type: 'weekly_summary', report_title: 'weekly_summary 报告 #8' }))
      .toBe('员工周报汇总 · #8')
    expect(reportDisplayTitle({ id: 31, report_type: 'daily_summary', report_title: '员工日报汇总（2026-12-19）' }))
      .toBe('员工日报汇总（2026-12-19）')
  })

  it('真实模式只有管理员与经理可管理报告，演示模式保留完整体验', () => {
    for (const role of ['admin', 'manager']) {
      expect(canManageReports(role)).toBe(true)
      expect(canManageReports(role, true)).toBe(true)
    }
    for (const role of ['employee', 'team_leader', 'student', null, undefined, '']) {
      expect(canManageReports(role)).toBe(false)
      expect(canManageReports(role, true)).toBe(true)
    }
  })

  it('按服务端字段推导阶段，并保留正式历史版', () => {
    expect(stageOf({ status: 'completed', is_formal: 1, is_current: 1 })).toBe('formal')
    expect(stageOf({ status: 'completed', is_formal: 1, is_current: 0 })).toBe('formal_history')
    expect(stageOf({ status: 'completed', is_formal: 0 })).toBe('draft')
    expect(stageOf({ status: 'failed' })).toBe('failed')
    expect(stageOf({ status: 'generating' })).toBe('generating')
    expect(stageLabel('formal_history')).toBe('正式版 · 历史')
  })

  it('报告周期与时间缺失时显示明确占位', () => {
    expect(reportPeriod({ period_start: '2026-12-18', period_end: '2026-12-19' })).toBe('2026-12-18 至 2026-12-19')
    expect(reportPeriod({ period_start: '2026-12-19' })).toBe('2026-12-19')
    expect(reportPeriod({})).toBe('统计周期未提供')
    expect(formatWhen('2026-12-20T08:09:10.123456')).toBe('2026-12-20 08:09')
    expect(formatWhen(null)).toBe('暂无记录')
  })

  it('把常见 Cron 转为中文，未知表达式保留原文', () => {
    expect(describeCron('0 18 * * 1-5')).toBe('工作日 18:00')
    expect(describeCron('0 17 * * 5')).toBe('每周五 17:00')
    expect(describeCron('30 18 * * 1')).toBe('每周一 18:30')
    expect(describeCron('0 8 1 * *')).toBe('每月 1 日 08:00')
    expect(describeCron('0 18 * * 1,3')).toBe('0 18 * * 1,3')
    expect(describeCron('')).toBe('未设置')
  })

  it('仅全公司口径的员工日报汇总可立即执行', () => {
    expect(isScheduleRunnable({ report_type: 'daily_summary', department_scope: null })).toBe(true)
    expect(isScheduleRunnable({ report_type: 'weekly_summary', department_scope: null })).toBe(false)
    expect(isScheduleRunnable({ report_type: 'daily_summary', department_scope: '100,101' })).toBe(false)
    expect(scheduleTitle({ id: 3, report_type: 'weekly_summary' })).toBe('员工周报汇总 · 定时任务 #3')
    expect(scheduleTitle({ id: 3, schedule_name: '员工周报汇总（2026-12-20）' })).toBe('员工周报汇总（2026-12-20）')
  })

  it('接收人数组和数据库逗号串使用同一安全口径', () => {
    expect(recipientsLabel([2, 3, 3])).toBe('2 人 · 用户 ID 2、3')
    expect(recipientsLabel('2,4,4')).toBe('2 人 · 用户 ID 2、4')
    expect(recipientsLabel([])).toBe('未配置接收人')
    expect(recipientsLabel('abc')).toBe('未配置接收人')
  })

  it('下载文件名优先解析 RFC 5987，并清除路径字符', () => {
    expect(filenameFromDisposition("attachment; filename=report-31.pdf", 'fallback.pdf')).toBe('report-31.pdf')
    expect(filenameFromDisposition("attachment; filename*=UTF-8''%E5%91%98%E5%B7%A5%E6%97%A5%E6%8A%A5.pdf", 'fallback.pdf'))
      .toBe('员工日报.pdf')
    expect(filenameFromDisposition('attachment; filename="../evil:name?.pdf"', 'fallback.pdf')).toBe('.._evil_name_.pdf')
    expect(filenameFromDisposition('', 'report-31-v1.pdf')).toBe('report-31-v1.pdf')
  })

  it('展示文本移除标签和不可见控制符，限制长度', () => {
    expect(cleanText('<script>alert(1)</script>\u0000  报告', 40)).toBe('script alert(1) /script 报告')
    expect(cleanText('abcdefgh', 4)).toBe('abcd')
    expect(cleanText(null)).toBe('')
  })

  it('AI 草稿只开放四类通用报告，并校验观察日', () => {
    expect(AI_DRAFT_TYPES.map((item) => item.value)).toEqual(['customer_ops', 'daily_summary', 'weekly_summary', 'complaint_weekly'])
    expect(AI_DRAFT_TYPES.map((item) => item.code)).toEqual(['M5-01', 'M5-02', 'M5-03', 'M5-05'])
    expect(validateAiDraftDate('2026-11-02')).toBe(true)
    expect(validateAiDraftDate('2024-02-29')).toBe(true)
    expect(validateAiDraftDate('2026-02-30')).toBe(false)
    expect(validateAiDraftDate('2026-1-2')).toBe(false)
    expect(validateAiDraftDate('')).toBe(false)
    expect(isAiDraftReport({ trigger_source: 'ai_draft' })).toBe(true)
    expect(isAiDraftReport({ trigger_source: 'manual_preview' })).toBe(false)
  })

  it('审计状态与 AI 记录只读取已返回的结构化字段', () => {
    expect(auditStatusLabel('approved')).toBe('已通过')
    expect(auditStatusLabel('pending')).toBe('待审核')
    expect(auditStatusLabel('<img src=x>')).toBe('img src=x')
    expect(auditStatusLabel('')).toBe('未提供')
    const run = { validation: { passed: true }, audit: { audit_status: 'approved' } }
    expect(aiRunFromReport({ report_content: { ai_run: run } })).toBe(run)
    expect(aiRunFromReport({})).toBeNull()
  })

  it('审计未通过和保存失败给出明确、非虚构的阻断说明', () => {
    const audit = { audit_status: 'pending', risk_level: 'high', audit_model: '演示审计模型', audit_reason: '模型同源' }
    const run = { workflow_run_id: 'demo-dify-110', validation: { passed: true }, audit }
    const blocked = aiFailureDetails({ status: 409, code: 4003, data: { draft_saved: false, ai_verified: true, ai_run: run, audit } }, { demoMode: true })
    expect(blocked.kind).toBe('blocked')
    expect(blocked.title).toContain('独立审计未放行')
    expect(blocked.notice).toContain('未保存')
    expect(blocked.detail).toContain('演示模拟')
    expect(blocked.audit).toEqual(audit)
    expect(blocked.run).toEqual(run)
    const invalid = aiFailureDetails({ status: 502, code: 5001, data: { draft_saved: false, workflow_run_id: 'run-1' }, serverMessage: 'AI 内容未通过引用校验' })
    expect(invalid.kind).toBe('validation')
    expect(invalid.title).toContain('未通过校验')
    expect(invalid.detail).toContain('引用校验')
    const noConfig = aiFailureDetails({ status: 409, code: 5001, serverMessage: '该报告的 AI 草稿服务尚未配置' })
    expect(noConfig.kind).toBe('config')
    const expired = aiFailureDetails({ status: 401, serverMessage: 'whatever' })
    expect(expired.kind).toBe('auth')
    expect(expired.detail).not.toContain('whatever')
  })
})
