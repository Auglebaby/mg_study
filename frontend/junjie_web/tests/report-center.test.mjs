import { describe, expect, it } from 'vitest'
import {
  REPORT_TYPES,
  cleanText,
  describeCron,
  filenameFromDisposition,
  formatWhen,
  isScheduleRunnable,
  recipientsLabel,
  reportDisplayTitle,
  reportPeriod,
  scheduleTitle,
  stageLabel,
  stageOf,
  typeLabel,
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
})
