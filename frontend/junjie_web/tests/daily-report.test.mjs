import { describe, expect, it } from 'vitest'
import {
  buildDailyPayload, dailyEditorValues, DAILY_LIMITS, shanghaiToday, splitDailyLines, validateDailyDate
} from '../integration/daily-report.js'

describe('员工本人日报的日期、文本与提交前校验', () => {
  it('按上海业务时区计算今天，跨 UTC 午夜后日期前进', () => {
    expect(shanghaiToday(new Date('2026-12-20T15:59:59Z'))).toBe('2026-12-20')
    expect(shanghaiToday(new Date('2026-12-20T16:00:00Z'))).toBe('2026-12-21')
  })

  it('只接受真实的今天或过去日期，拒绝未来与不存在的日期', () => {
    expect(validateDailyDate('2026-12-21', '2026-12-21')).toBeNull()
    expect(validateDailyDate('2026-11-02', '2026-12-21')).toBeNull()
    expect(validateDailyDate('2026-02-29', '2026-12-21')).toContain('有效')
    expect(validateDailyDate('2026-12-22', '2026-12-21')).toContain('未来')
    expect(validateDailyDate('2026-02-30', '2026-12-21')).toContain('有效')
  })

  it('三项文本按行规范化，仅今日完成必填，空白与多余行尾不提交', () => {
    expect(buildDailyPayload({
      content: '  完成材料核对  \r\n\r\n整理申请进度\r\n',
      risks: '\r\n  暂无需要协调的风险  \r\n',
      next_plan: '继续跟进意向学生\r\n'
    })).toEqual({
      ok: true,
      payload: {
        content: '完成材料核对\n整理申请进度',
        risks: '暂无需要协调的风险',
        next_plan: '继续跟进意向学生'
      }
    })
    expect(buildDailyPayload({ content: ' \n ', risks: '', next_plan: '' })).toMatchObject({ ok: false, key: 'content' })
    expect(buildDailyPayload({ content: '完成一项' })).toEqual({
      ok: true, payload: { content: '完成一项', risks: '', next_plan: '' }
    })
  })

  it('限制单条长度、行数、总长度和不可见控制字符', () => {
    expect(buildDailyPayload({ content: '工'.repeat(DAILY_LIMITS.contentLine) }).ok).toBe(true)
    expect(buildDailyPayload({ content: '工'.repeat(DAILY_LIMITS.contentLine + 1) })).toMatchObject({ ok: false, key: 'content' })
    expect(buildDailyPayload({ content: '完成一项', risks: '险'.repeat(DAILY_LIMITS.riskLine + 1) })).toMatchObject({ ok: false, key: 'risks' })
    expect(buildDailyPayload({ content: '完成一项', next_plan: '计'.repeat(DAILY_LIMITS.planLine + 1) })).toMatchObject({ ok: false, key: 'next_plan' })
    expect(buildDailyPayload({ content: Array.from({ length: 51 }, (_, index) => `事项${index}`).join('\n') })).toMatchObject({ ok: false, key: 'content' })
    expect(buildDailyPayload({ content: '完成\u0007异常字符' })).toMatchObject({ ok: false, key: 'content' })
    expect(buildDailyPayload({ content: '字'.repeat(DAILY_LIMITS.raw + 1) })).toMatchObject({ ok: false, key: 'content' })
  })

  it('读取已保存记录时只回填本人三项内容，不依赖服务端数组格式', () => {
    expect(dailyEditorValues(null)).toEqual({ content: '', risks: '', next_plan: '' })
    expect(dailyEditorValues({
      completed_today: '完成材料核对', risks_text: '等待院校回复', tomorrow_plan: '继续跟进'
    })).toEqual({ content: '完成材料核对', risks: '等待院校回复', next_plan: '继续跟进' })
    expect(splitDailyLines('一\r\n二\n\n 三 ')).toEqual(['一', '二', '三'])
  })
})
