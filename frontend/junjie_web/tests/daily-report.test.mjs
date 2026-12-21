import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import {
  buildAnalysisView, buildDailyPayload, buildSingleDailyPayload, buildStructuredDailyPayload, canWithdrawReport, dailyEditorValues,
  createPcmDownsampler, DAILY_LIMITS, joinVoiceText, shanghaiToday, singleEditorValue, splitDailyLines,
  validAnalysis, validateDailyDate, VOICE_STREAM_MAX_SECONDS
} from '../integration/daily-report.js'

describe('员工本人日报的日期、文本与提交前校验', () => {
  it('仅今天已提交的日报显示撤回入口；历史、草稿与空记录不可撤回', () => {
    const today = '2026-12-21'
    expect(canWithdrawReport({ status: 'submitted', report_date: today }, today)).toBe(true)
    expect(canWithdrawReport({ status: 'submitted', report_date: '2026-12-20' }, today)).toBe(false)
    expect(canWithdrawReport({ status: 'draft', report_date: today }, today)).toBe(false)
    expect(canWithdrawReport({ status: 'withdrawn', report_date: today }, today)).toBe(false)
    expect(canWithdrawReport(null, today)).toBe(false)
    const source = readFileSync(new URL('../integration/daily-report.js', import.meta.url), 'utf8')
    expect(source).toContain('daily-withdraw-report')
    expect(source).toContain('daily-confirm-withdraw')
    expect(source).toContain('/withdraw`')
    expect(source).toContain('expected_update_time: current.update_time')
    expect(source).not.toContain('个人不可再修改或撤回')
    expect(source).toContain('原提交内容已保留在修订记录中')
  })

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

  it('单框保留自由段落原文，不拆栏、不补写；空白、超长和控制字符拒绝', () => {
    const raw = '今天核对了学员日报，并跟进三位家长反馈。\r\n\r\n发现材料缺语言成绩证明，明天继续整理交接材料。'
    expect(buildSingleDailyPayload('  ' + raw + '\n')).toEqual({
      ok: true,
      payload: { raw_text: raw.replace(/\r\n?/g, '\n') }
    })
    expect(buildSingleDailyPayload(' \n ')).toMatchObject({ ok: false, key: 'raw_text' })
    expect(buildSingleDailyPayload('字'.repeat(DAILY_LIMITS.raw + 1))).toMatchObject({ ok: false, key: 'raw_text' })
    expect(buildSingleDailyPayload('材料\x00异常')).toMatchObject({ ok: false, key: 'raw_text' })
    expect(singleEditorValue({ raw_text: raw })).toBe(raw)
    expect(singleEditorValue({ completed_today: '完成材料核对', risks_text: '等回复', tomorrow_plan: '继续跟进' }))
      .toBe('完成材料核对\n等回复\n继续跟进')
  })

  it('AI 整理建议只有显式采用才随单框原文保存，原文字段不被替换', () => {
    const draft = {
      completed_today: ['核对学员日报', '跟进家长反馈'],
      key_progress: ['完成首轮核对'],
      issues_and_risks: ['两份材料缺语言成绩证明'],
      coordination_needed: ['请同事确认截止时间'],
      tomorrow_plan: ['继续整理交接材料']
    }
    const source = '自由写的一段原文，保持原样。'
    const built = buildStructuredDailyPayload('  ' + source + ' ', draft)
    expect(built.ok).toBe(true)
    expect(built.payload.raw_text).toBe(source)
    expect(built.payload.structured_sections).toEqual(draft)
    expect(buildStructuredDailyPayload(source, { ...draft, extra: ['不采用'] })).toMatchObject({ ok: false })
    expect(buildStructuredDailyPayload(source, { ...draft, completed_today: [] })).toMatchObject({ ok: false })
  })

  it('AI 分析仅接受五键结构：写得好不好、完成、风险遗漏、管理提炼与建议', () => {
    const valid = {
      overall: '原文说明了主要动作，但结果还不够具体。',
      completed: ['核对学员日报。'], risks_or_gaps: ['处理结果原文未说明。'],
      manager_brief: '已核对学员日报，等待后续反馈。', suggestions: ['补充处理结果。']
    }
    expect(validAnalysis(valid)).toBe(true)
    expect(validAnalysis({ ...valid, score: 90 })).toBe(false)
    expect(validAnalysis({ ...valid, overall: '  ' })).toBe(false)
    expect(validAnalysis({ ...valid, completed: '核对学员日报' })).toBe(false)
    expect(validAnalysis({ ...valid, suggestions: [''] })).toBe(false)
    expect(validAnalysis(null)).toBe(false)
    const view = buildAnalysisView({ analysis: valid, workflow_run_id: 'run-ui-1', persisted: true, formal: true })
    expect(view.analysis).toEqual(valid)
    expect(view).toMatchObject({ workflow_run_id: 'run-ui-1', persisted: false, formal: false })
    expect(buildAnalysisView({ ...valid, workflow_run_id: 'run-ui-1' })).toBeNull()
    expect(buildAnalysisView({ analysis: { ...valid, score: 90 } })).toBeNull()
  })
})

describe('本机流式语音的文本拼接与 PCM 降采样', () => {
  it('空框直接填入口述，已有原文只追加并保留原文', () => {
    expect(joinVoiceText('', ' 今天完成核对。 ')).toBe('今天完成核对。')
    expect(joinVoiceText('   ', '今天完成核对。')).toBe('今天完成核对。')
    expect(joinVoiceText('原文第一段', '口述尾段')).toBe('原文第一段\n口述尾段')
    expect(joinVoiceText('原文\n', '口述尾段')).toBe('原文\n口述尾段')
    expect(joinVoiceText('原文末尾 ', '口述尾段')).toBe('原文末尾 口述尾段')
    expect(joinVoiceText('原有手写', '')).toBe('原有手写')
    expect(VOICE_STREAM_MAX_SECONDS).toBe(40)
  })

  it('48k 与 44.1k 麦克风样本跨回调保持连续并输出单声道 Pcm16', () => {
    for (const rate of [48000, 44100]) {
      const down = createPcmDownsampler(rate, 16000)
      const parts = []
      for (let n = 0; n < 20; n++) {
        const input = new Float32Array(4096).fill(0.5)
        parts.push(down.push(input))
      }
      const all = Float32Array.from(parts.flatMap(part => [...part]))
      expect(Math.abs(all.length - Math.round(4096 * 20 * 16000 / rate))).toBeLessThanOrEqual(2)
      for (const value of all) expect(Math.abs(Math.abs(value) - 16384)).toBeLessThanOrEqual(1)
      expect(parts.flatMap(part => [...part]).some(value => value !== 0)).toBe(true)
      expect(createPcmDownsampler(rate).push(new Float32Array(0)).length).toBe(0)
    }
    expect(() => createPcmDownsampler(12000)).toThrow()
  })
})
