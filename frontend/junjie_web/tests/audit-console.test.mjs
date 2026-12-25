import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { auditActionLabel, auditStatusLabel, auditTargetLabel, auditTime } from '../integration/audit-console.js'

describe('操作审计日志台账展示', () => {
  it('保留技术字段原值，并为常见动作与对象提供中文标签', () => {
    expect(auditActionLabel('llm_audit')).toBe('模型调用')
    expect(auditActionLabel('db_write')).toBe('数据写入')
    expect(auditActionLabel('custom_action')).toBe('custom_action')
    expect(auditTargetLabel('daily_management_ai_observation')).toBe('管理观察草稿')
    expect(auditTargetLabel('report_generation')).toBe('报告草稿')
    expect(auditTargetLabel('unknown_table')).toBe('unknown_table')
    expect(auditStatusLabel('approved')).toBe('通过')
    expect(auditStatusLabel('pending')).toBe('待审核')
    expect(auditStatusLabel('bypassed')).toBe('已跳过')
    expect(auditStatusLabel('constructor')).toBe('constructor')
  })

  it('列表显示到分钟，详情保留完整秒；空值使用明确占位', () => {
    expect(auditTime('2026-12-22T16:43:07')).toBe('2026-12-22 16:43')
    expect(auditTime('2026-12-22T16:43:07', true)).toBe('2026-12-22 16:43:07')
    expect(auditTime(null)).toBe('—')
  })

  it('采用单一表格式台账，查看在行下展开详情而非另起模态卡片', () => {
    const source = readFileSync(new URL('../integration/audit-console.js', import.meta.url), 'utf8')
    const css = readFileSync(new URL('../integration/audit-console.css', import.meta.url), 'utf8')
    for (const label of ['时间', '用户', '模块', '动作', '对象', '结论', '审计模型', '详情']) expect(source).toContain(`'${label}'`)
    expect(source).toContain("h('table', 'ja-table'")
    expect(source).toContain("h('tr', 'ja-detail-row', td)")
    expect(source).toContain("h('details', 'ja-evidence-box'")
    expect(source).toContain('查看脱敏操作快照')
    expect(source).not.toContain('window.open')
    expect(source).not.toContain('showModal')
    expect(css).toContain('.ja-inline-detail')
    expect(css).toContain('.ja-pill.ja-approved')
    expect(css).toContain('width: calc(100vw - 47px)')
    expect(source).toContain("h('td', 'ja-detail-cell', holder)")
    expect(css).not.toContain('.ja-evidence{background:#122b25')
  })

  it('保留管理员权限、追加式人工复核与待审核不可放行边界', () => {
    const source = readFileSync(new URL('../integration/audit-console.js', import.meta.url), 'utf8')
    expect(source).toContain("if (ctx.role !== 'admin')")
    expect(source).toContain('/logs/${id}/review')
    expect(source).not.toContain('/manual-review')
    expect(source).toContain("item.original_audit_status === 'approved' || item.original_audit_status === 'rejected'")
    expect(source).toContain('待审、无结论、已跳过或失败记录不能由人工一键放行')
    expect(source).toContain("await ctx.api(`${BASE}/logs/${id}`")
  })
})
