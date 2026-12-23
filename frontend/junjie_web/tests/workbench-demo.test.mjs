import { afterAll, beforeAll, describe, expect, it } from 'vitest'

class MemoryStorage {
  #data = new Map()
  getItem(key) { return this.#data.has(key) ? this.#data.get(key) : null }
  setItem(key, value) { this.#data.set(key, String(value)) }
  removeItem(key) { this.#data.delete(key) }
}

const originals = {}
let demo
const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai' }).format(new Date())

beforeAll(async () => {
  for (const key of ['localStorage', 'sessionStorage', 'location']) Object.defineProperty(globalThis, key, { value: originals[key], configurable: true, writable: true })
  globalThis.localStorage = new MemoryStorage()
  globalThis.sessionStorage = new MemoryStorage()
  globalThis.location = new URL('http://demo.local/workbench/')
  globalThis.window = { sessionStorage: globalThis.sessionStorage }
  demo = await import('../../junqin_web/workbench/demo-api.mjs')
})

afterAll(() => {
  for (const key of Object.keys(originalDefined())) delete globalThis[key]
})

function originalDefined() { return { localStorage: 1, sessionStorage: 1, location: 1, window: 1 } }

describe('工作台全量演示数据', () => {
  it('只有显式进入演示才切换模式，退出后清除入口及其子模式', () => {
    expect(demo.isFullDemo()).toBe(false)
    demo.enterFullDemo()
    expect(demo.isFullDemo()).toBe(true)
    expect(sessionStorage.getItem('junjie.report.demoMode')).toBe('1')
    expect(sessionStorage.getItem('junjie.org.demoMode')).toBe('1')
    expect(demo.DEMO_PROFILE.role_code).toBe('admin')
    demo.exitFullDemo()
    expect(demo.isFullDemo()).toBe(false)
    expect(sessionStorage.getItem('junjie.report.demoMode')).toBeNull()
    expect(sessionStorage.getItem('junjie.org.demoMode')).toBeNull()
    demo.enterFullDemo()
  })

  it('日报的整理、分析、保存、提交、撤回和经理台账都在本页完成', async () => {
    const api = demo.demoApi
    const current = await api(`/api/junjie/daily-reports/me/${day}`)
    expect(current.report.status).toBe('draft')
    const draft = await api('/api/junjie/daily-reports/me/ai-draft', { body: { text: '今天完成申请材料复核，明天继续跟进。', report_date: day } })
    expect(Object.keys(draft.draft).sort()).toEqual(['completed_today', 'coordination_needed', 'issues_and_risks', 'key_progress', 'tomorrow_plan'])
    expect(Object.values(draft.draft).every(Array.isArray)).toBe(true)
    expect(draft.workflow_run_id).toMatch(/^demo-/)
    const analysis = await api('/api/junjie/daily-reports/me/ai-analyze', { body: { text: current.report.raw_text, report_date: day } })
    expect(Object.keys(analysis.analysis).sort()).toEqual(['completed', 'manager_brief', 'overall', 'risks_or_gaps', 'suggestions'])
    expect(analysis.persisted).toBe(false)
    expect(analysis.formal).toBe(false)
    const saved = await api(`/api/junjie/daily-reports/me/${day}`, { method: 'PUT', body: { raw_text: '演示保存：核对申请材料。', structured_sections: draft.draft } })
    expect(saved.saved).toBe(true)
    expect(saved.report.raw_text).toContain('演示保存')
    const submitted = await api(`/api/junjie/daily-reports/me/${day}/submit`, { method: 'POST', body: { raw_text: '演示提交：核对申请材料。' } })
    expect(submitted.report.status).toBe('submitted')
    const withdrawn = await api(`/api/junjie/daily-reports/me/${day}/withdraw`, { method: 'POST', body: {} })
    expect(withdrawn.withdrawn).toBe(true)
    expect(withdrawn.report.status).toBe('draft')
    const ledger = await api(`/api/junjie/daily-reports/me/ledger?start_date=${day}&end_date=${day}`)
    expect(ledger.items.length).toBeGreaterThan(0)
    const managed = await api(`/api/junjie/daily-reports/manage/ledger?report_date=${day}`)
    expect(managed.members).toHaveLength(6)
    expect(managed.summary.submitted).toBe(3)
  })

  it('演示看板生成本地模拟解读，不要求真实登录令牌', async () => {
    const { demoDashboardData, demoDashboards } = await import('../../junjie_web/integration/demo-data.js')
    const dashboard = await import('../../junjie_web/src/api.ts')
    expect(typeof dashboard.demoDashboardSummary).toBe('function')
    const summary = dashboard.demoDashboardSummary(demoDashboardData(demoDashboards().items[0].id, day))
    expect(summary.available).toBe(true)
    expect(summary.demo).toBe(true)
    expect(summary.summary).toContain('演示')
  })

  it('生命周期的新增和修改刷新后可见，权威列表不被复制成两份', async () => {
    const api = demo.demoApi
    const before = await api('/api/qimei/workspace/applications?student_id=801')
    expect(before.items.length).toBeGreaterThan(0)
    const created = await api('/api/qimei/workspace/applications', { method: 'POST', body: { student_id: 801, target_school: '【演示】互动新增大学', target_major: '数据科学', country: '新加坡' } })
    expect(created.message).toContain('未写入真实系统')
    const after = await api('/api/qimei/workspace/applications?student_id=801')
    expect(after.items.some(x => x.id === created.id && x.target_school === '【演示】互动新增大学')).toBe(true)
    await api('/api/qimei/workspace/applications/9101', { method: 'PUT', body: { stage: '已递交' } })
    expect((await api('/api/qimei/workspace/applications?student_id=801')).items.find(x => x.id === 9101).stage).toBe('已递交')
    const tasks = await api('/api/qimei/workspace/tasks')
    expect(tasks.items.length).toBe(3)
    await api('/api/qimei/workspace/tasks/9201', { method: 'PUT', body: { status: 'done', result: '演示完成' } })
    expect((await api('/api/qimei/workspace/tasks')).items.find(x => x.id === 9201).status).toBe('done')
  })

  it('文书生成、监护人授权与事件跟进复用同一份内存集合', async () => {
    const api = demo.demoApi
    await api('/api/qimei/doc-ai/documents?student_id=801')
    const generated = await api('/api/qimei/doc-ai/documents/generate', { method: 'POST', body: { student_id: 801, title: '【演示】互动生成的文书', doc_type: 'personal_statement' } })
    expect(generated.id).toBeTruthy()
    expect(generated.content).toContain('演示')
    expect((await api('/api/qimei/doc-ai/documents?student_id=801')).items.some(x => x.id === generated.id)).toBe(true)
    await api('/api/qimei/admin/guardians?student_id=801')
    const scoped = await api('/api/qimei/workspace/guardians/9701/scope', { method: 'POST', body: { visible_scopes: ['progress'], can_confirm_documents: false } })
    expect(scoped.visible_scopes).toEqual(['progress'])
    expect(scoped.can_confirm_documents).toBe(false)
    const revoked = await api('/api/qimei/admin/guardians/9701/revoke', { method: 'POST', body: {} })
    expect(revoked.state).toBe('revoked')
    expect((await api('/api/qimei/admin/guardians?student_id=801')).items.find(x => x.id === 9701).state).toBe('revoked')
    await api('/api/qimei/admin/silence-recalls?student_id=801')
    await api('/api/qimei/admin/silence-recalls/780/feedback', { method: 'POST', body: { outcome: 'contacted' } })
    expect((await api('/api/qimei/admin/silence-recalls?student_id=801')).items.find(x => x.event_id === 780).status).toBe('contacted')
  })

  it('切换演示学生显示对应档案，阶段修改按学生隔离', async () => {
    const api = demo.demoApi
    const lin = await api('/api/qimei/workspace/profile?student_id=802')
    expect(lin.detail.student.name).toContain('林一诺')
    const changed = await api('/api/qimei/lifecycle/overview', { method: 'PUT', body: { student_id: 802, current_stage: 'submitted', notes: '演示更新' } })
    expect(changed.current_stage_label).toBe('已递交')
    expect((await api('/api/qimei/lifecycle/overview?student_id=802')).lifecycle.current_stage_label).toBe('已递交')
    expect((await api('/api/qimei/lifecycle/overview?student_id=801')).lifecycle.current_stage_label).toBe('申请准备')
    expect((await api('/api/qimei/workspace/archive?student_id=803')).detail.student.name).toContain('周予安')
  })

  it('待审审计仍拒绝人工放行，终审记录只追加复核且保留AI原判', async () => {
    const api = demo.demoApi
    await expect(api('/api/junjie/audit/logs/6109/review', { method: 'POST', body: { decision: 'approved', reason: '演示' } })).rejects.toMatchObject({ status: 409 })
    const pending = await api('/api/junjie/audit/logs/6109')
    expect(pending.effective_status).toBe('pending')
    expect(pending.reviews).toHaveLength(0)
    const reviewed = await api('/api/junjie/audit/logs/6108/review', { method: 'POST', body: { decision: 'approved', reason: '演示人工复核意见' } })
    expect(reviewed.ok).toBe(true)
    const detail = await api('/api/junjie/audit/logs/6108')
    expect(detail.original_audit_status).toBe('rejected')
    expect(detail.effective_status).toBe('approved')
    expect(detail.reviews).toHaveLength(1)
    expect(detail.reviews[0].reason).toBe('演示人工复核意见')
  })

  it('未覆盖的模拟入口显式失败，不偷偷访问真实后端', async () => {
    await expect(demo.demoApi('/api/qimei/not-a-real-demo-endpoint', { method: 'PATCH', body: {} })).rejects.toThrow(/未写入真实系统|暂未覆盖|没有这条记录|不存在/)
  })
})
