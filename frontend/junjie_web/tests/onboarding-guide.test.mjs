import { describe, expect, it } from 'vitest'
import {
  guideFailureMessage, isOnboardingIntent, validateOnboardingResult
} from '../integration/onboarding-guide.js'

describe('新人入职指引的意图路由、展示白名单与错误说明', () => {
  it('明确的新人、报到、试用期与转正问题进入入职指引', () => {
    for (const query of [
      '新人入职需要准备什么？', '新人第一周要做什么？', '新员工报到材料有哪些',
      '入职流程和试用期转正流程是什么', '报到需要准备哪些材料', '公司新人指南在哪里'
    ]) expect(isOnboardingIntent(query), query).toBe(true)
  })

  it('通用工单、请假、报销、成绩问题不被强意图规则抢占', () => {
    for (const query of ['待处理工单', '查看工单', '查看请假记录', '请假申请流程', '报销流程', '查询学生成绩', '']) {
      expect(isOnboardingIntent(query), query).toBe(false)
    }
  })

  it('公司假期制度的知识问答进入公司指引，不误路由办理动作', () => {
    for (const query of [
      '有假期吗', '公司有哪些假期？', '年假有多少天？', '年假怎么休', '病假需要什么材料？',
      '试用期有年假吗', '婚假多少天', '调休怎么算？', '员工的产假政策是什么',
      '年假有吗', '年假有没有', '年假能休吗？', '年假可以请吗', '可不可以请年假', '休年假有工资吗',
      '病假怎么请', '婚假有几天', '产假多久', '陪产假能休几天', '休假制度是什么'
    ]) expect(isOnboardingIntent(query), query).toBe(true)
    for (const query of ['我要请年假', '帮我提交病假申请', '帮我取消请假', '我的年假余额还有多少天', '我有年假余额吗', '帮我查一下年假还剩几天'])
      expect(isOnboardingIntent(query), query).toBe(false)
  })

  it('只接受四类展示字段，引用去重，保留转人工布尔值', () => {
    expect(validateOnboardingResult({
      answer: '第一周先完成入职登记。',
      citations: ['公司新人指南.docx', '公司新人指南.docx'],
      need_human_handoff: true,
      handoff_summary: '请向人力确认材料。',
      extra: '不会进入展示对象'
    })).toEqual({
      answer: '第一周先完成入职登记。',
      citations: ['公司新人指南.docx'],
      need_human_handoff: true,
      handoff_summary: '请向人力确认材料。',
      handoff_offer: null
    })
    expect(validateOnboardingResult({
      answer: '需要人工确认。', citations: ['公司新人指南.docx'], need_human_handoff: true,
      handoff_summary: '请向人力确认材料。',
      handoff_offer: { available: true, requires_confirmation: true, recommended_summary: '请人工确认材料。', token: 'ignored', assigned_to: 'ignored' }
    }).handoff_offer).toEqual({ available: true, requires_confirmation: true, recommended_summary: '请人工确认材料。' })
    expect(validateOnboardingResult({
      answer: '普通回答。', citations: [], need_human_handoff: false, handoff_summary: '',
      handoff_offer: { available: true, requires_confirmation: true, recommended_summary: '不应出现' }
    }).handoff_offer).toBeNull()
    expect(validateOnboardingResult({
      answer: '回答', citations: [], need_human_handoff: false, handoff_summary: ''
    }).citations).toEqual([])
  })

  it('缺失或类型错误的回答、引用、转人工状态全部拒绝', () => {
    const valid = { answer: '回答', citations: ['指南'], need_human_handoff: false, handoff_summary: '' }
    for (const broken of [
      null, { ...valid, answer: ' ' }, { ...valid, citations: '指南' },
      { ...valid, citations: [''] }, { ...valid, need_human_handoff: 'true' }, { ...valid, handoff_summary: null }
    ]) expect(() => validateOnboardingResult(broken)).toThrow()
  })

  it('失败按状态给可理解的说明，不把上游故障说成正常回答', () => {
    expect(guideFailureMessage({ status: 503 })).toContain('尚未配置')
    expect(guideFailureMessage({ status: 502 })).toContain('没有展示回答')
    expect(guideFailureMessage({ status: 403 })).toContain('无权')
    expect(guideFailureMessage(new Error('自定义校验失败'))).toBe('自定义校验失败')
  })
})
