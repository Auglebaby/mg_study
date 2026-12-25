import { describe, expect, it } from 'vitest'
import { routeAssistantIntent } from '../integration/assistant-router.js'
import { answerDemoOrg, buildDemoDirectory, isOrgDemoMode } from '../integration/org-demo-data.js'
import { readFileSync } from 'node:fs'

describe('企业助手统一自动路由', () => {
  it('无待办时逐轮匹配入职、组织和通用来源', () => {
    expect(routeAssistantIntent('新人第一天报到需要准备什么材料？').target).toBe('onboarding')
    expect(routeAssistantIntent('教务与学生服务部的负责人是谁？').target).toBe('org')
    expect(routeAssistantIntent('查看组织架构').target).toBe('org')
    expect(routeAssistantIntent('查看请假记录').target).toBe('general')
    expect(routeAssistantIntent('帮我取消请假').target).toBe('general')
    expect(routeAssistantIntent('有假期吗').target).toBe('onboarding')
    expect(routeAssistantIntent('公司有哪些假期？').target).toBe('onboarding')
    expect(routeAssistantIntent('年假有多少天').target).toBe('onboarding')
    expect(routeAssistantIntent('年假有吗').target).toBe('onboarding')
    expect(routeAssistantIntent('年假能休吗？').target).toBe('onboarding')
    expect(routeAssistantIntent('休年假有工资吗').target).toBe('onboarding')
    expect(routeAssistantIntent('我要请年假').target).toBe('general')
    expect(routeAssistantIntent('我的年假余额还有多少天').target).toBe('general')
  })
  it('上一轮来源不粘住下一轮', () => {
    expect(routeAssistantIntent('试用期如何转正？').target).toBe('onboarding')
    expect(routeAssistantIntent('查询学生成绩').target).toBe('general')
    expect(routeAssistantIntent('申请与文书部有哪些成员？').target).toBe('org')
    expect(routeAssistantIntent('待处理工单').target).toBe('general')
  })
  it('待确认时只允许通用助手的确认取消修改跟进', () => {
    for (const text of ['确认执行', '取消', '好的', '请修改', '取消操作']) {
      const result = routeAssistantIntent(text, { pending: { stage: 'awaiting_confirm' } })
      expect(result.target).toBe('general')
      expect(result.reason).toBe('pending-follow-up')
    }
    for (const text of ['查看组织架构', '新人第一天报到需要准备什么材料？', '查看请假记录']) {
      expect(routeAssistantIntent(text, { pending: { stage: 'awaiting_confirm' } }).target).toBe('blocked')
    }
  })
})

describe('显式组织演示数据', () => {
  it('未显式开启时不是演示', () => {
    expect(isOrgDemoMode()).toBe(false)
  })
  it('模拟目录自洽且不输出原始手机号', () => {
    const d = buildDemoDirectory()
    expect(d.data_mode).toBe('demo')
    expect(d.departments).toHaveLength(7)
    expect(d.stats.employee_count).toBe(18)
    expect(new Set(d.departments.map((x) => x.id)).size).toBe(7)
    for (const dept of d.departments) {
      expect(dept.manager_available).toBe(true)
      expect(dept.manager_id).toBe(dept.members[0].user_id)
      expect(dept.members.every((m) => m.contact_info_masked.includes('****'))).toBe(true)
      expect(dept.children.every((c) => d.departments.some((x) => x.id === c.id && x.parent_id === dept.id))).toBe(true)
    }
    for (const leader of d.leaders) {
      expect(leader.managed_departments.length).toBeGreaterThan(0)
      expect(leader.managed_departments.every((x) => d.departments.find((dept) => dept.id === x.id)?.manager_id === leader.user_id)).toBe(true)
    }
    expect(JSON.stringify(d)).not.toMatch(/1[3-9]\d{9}/)
  })
  it('回答始终标演示并引用模拟组织', () => {
    const dept = answerDemoOrg('新加坡项目组有哪些成员？')
    expect(dept.data_mode).toBe('demo')
    expect(dept.intent).toBe('department')
    expect(dept.answer_text).toContain('演示')
    expect(dept.citations).toEqual([{ type: 'department', id: 5, name: '新加坡项目组（演示）' }])
    const person = answerDemoOrg('江澄宁负责哪些部门？')
    expect(person.intent).toBe('person')
    expect(person.matches[0].managed_departments).toEqual(['新加坡项目组（演示）'])
    expect(answerDemoOrg('你能做什么').data_mode).toBe('demo')
  })
})

describe('个人台账统计契约', () => {
  it('只读取真实后端 summary 的键，不把计数别名显示成 undefined', () => {
    const source = readFileSync(new URL('../integration/daily-insights.js', import.meta.url), 'utf8')
    const paint = source.slice(source.indexOf('function paint()'), source.indexOf('panel._cleanup', source.indexOf('function paint()')))
    for (const obsolete of ['submitted_count', 'on_time_count', 'late_count', 'draft_count', 'overdue_missing_count']) {
      expect(paint).not.toContain(obsolete)
    }
    for (const key of ['s.total_days', 's.submitted', 's.on_time', 's.late', 's.draft', 's.overdue', 's.today_pending']) {
      expect(paint).toContain(key)
    }
  })
})
