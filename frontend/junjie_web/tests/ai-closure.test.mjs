import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { aiPreviewRows } from '../integration/daily-report.js'

describe('口述草稿展示与复核契约', () => {
  it('无转写原文时只省略可选行，不把 null 当文本渲染', () => {
    const draft = { key_progress: ['完成材料核对'], coordination_needed: ['等待院方回复'] }
    const rows = aiPreviewRows(draft)
    expect(rows.every(row => typeof row[0] === 'string' && typeof row[2] === 'string')).toBe(true)
    expect(rows.some(row => row[2].includes('完成材料核对'))).toBe(true)
    expect(rows.some(row => row[2].includes('等待院方回复'))).toBe(true)
    expect(rows.some(row => row[2].includes('口述原文'))).toBe(false)
  })

  it('有转写原文时显示，空建议使用明确占位', () => {
    const rows = aiPreviewRows({ key_progress: [], coordination_needed: [] }, '今天整理了三份材料')
    expect(rows.some(row => row[2] === '口述原文：今天整理了三份材料')).toBe(true)
    expect(rows.filter(row => row[2].includes('建议：无'))).toHaveLength(2)
  })

  it('人工复核提交路径与后端追加式路由一致', () => {
    const audit = readFileSync(new URL('../integration/audit-console.js', import.meta.url), 'utf8')
    expect(audit).toContain('/logs/${id}/review')
    expect(audit).not.toContain('/manual-review')
    const daily = readFileSync(new URL('../integration/daily-report.js', import.meta.url), 'utf8')
    expect(daily).toContain('/api/junjie/daily-reports/me/ai-draft')
    expect(daily).toContain('/api/junjie/daily-reports/me/ai/stream/start')
    expect(daily).toContain('/stream/${encodeURIComponent(v.sessionId)}/chunk')
    expect(daily).toContain('/stream/${encodeURIComponent(v.sessionId)}/finish')
  })
})
