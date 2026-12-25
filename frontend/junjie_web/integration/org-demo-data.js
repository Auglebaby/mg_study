// 仅显式演示模式使用；全部为固定生成的模拟数据，不读取、不写入任何真实组织记录。
const teams = [
  { id: 1, name: '启航国际教育（演示）', parent_id: null, manager_id: 101, duty: '统筹国际教育业务、学生服务与教学质量。', level: 1, members: [[101, '林予安（演示）', '总经理', '统筹公司经营与跨部门协作', '138****0101'], [102, '苏晚晴（演示）', '质控专员', '教学质量抽查与服务复盘', '138****0102'], [103, '陈星河（演示）', '行政主管', '办公运营与合规档案', '138****0103']] },
  { id: 2, name: '留学规划中心（演示）', parent_id: 1, manager_id: 104, duty: '负责留学方案设计、院校匹配和申请节奏管理。', level: 2, members: [[104, '周芷宁（演示）', '规划中心经理', '留学规划团队管理与重点客户方案', '138****0104'], [105, '顾承泽（演示）', '高级规划顾问', '英联邦院校方案与申请规划', '138****0105'], [106, '许清和（演示）', '规划顾问', '新加坡与澳新方向方案设计', '138****0106']] },
  { id: 3, name: '申请与文书部（演示）', parent_id: 1, manager_id: 107, duty: '负责申请材料制作、审核、递交与进度追踪。', level: 2, members: [[107, '沈知夏（演示）', '文书主管', '文书团队管理与申请质量复核', '138****0107'], [108, '陆景行（演示）', '高级文书顾问', '个人陈述打磨与面试材料准备', '138****0108'], [109, '程思齐（演示）', '文书顾问', '成绩单与推荐信材料审核', '138****0109']] },
  { id: 4, name: '学生服务中心（演示）', parent_id: 1, manager_id: 110, duty: '负责学生全周期服务、学习反馈与家校沟通。', level: 2, members: [[110, '顾南乔（演示）', '服务中心主管', '学生服务体系与重大事项协调', '138****0110'], [111, '唐可心（演示）', '班主任', '在读学生日常跟进与学习反馈', '138****0111'], [112, '季闻舟（演示）', '班主任', '行前指导与新生适应跟进', '138****0112']] },
  { id: 5, name: '新加坡项目组（演示）', parent_id: 2, manager_id: 113, duty: '新加坡院校项目运营、学生选拔与行前培训。', level: 3, members: [[113, '江澄宁（演示）', '项目负责人', '新加坡项目统筹与院校沟通', '138****0113'], [114, '宋知遥（演示）', '项目顾问', '新加坡项目宣讲与学生答疑', '138****0114']] },
  { id: 6, name: '行前与签证组（演示）', parent_id: 4, manager_id: 115, duty: '负责签证材料辅导、行前说明和境外紧急支持。', level: 3, members: [[115, '贺清欢（演示）', '签证主管', '签证政策研究与复杂个案支持', '138****0115'], [116, '温以宁（演示）', '签证顾问', '签证材料预审与行前培训', '138****0116']] },
  { id: 7, name: '质量控制组（演示）', parent_id: 4, manager_id: 117, duty: '负责服务记录复核、满意度回访与改进跟踪。', level: 3, members: [[117, '叶明棠（演示）', '质控组长', '服务抽样与改进计划跟进', '138****0117'], [118, '秦时安（演示）', '回访专员', '学习反馈回访与问题闭环', '138****0118']] }
]

export const ORG_DEMO_KEY = 'junjie.org.demoMode'
export function isOrgDemoMode() {
  try { return typeof window !== 'undefined' && window.sessionStorage.getItem(ORG_DEMO_KEY) === '1' } catch { return false }
}
export function setOrgDemoMode(enabled) {
  try { if (typeof window !== 'undefined') window.sessionStorage.setItem(ORG_DEMO_KEY, enabled ? '1' : '0') } catch { /* 无法存储时仍由内存状态控制 */ }
}

const positions = { admin: '管理员', manager: '经理', team_leader: '班主任', employee: '员工' }
function roleLabel(code) { return positions[code] || '内部员工' }

export function buildDemoDirectory() {
  const all = []
  const departments = teams.map((t) => {
    const members = t.members.map(([user_id, real_name, position_name, job_duty, contact_info_masked], index) => ({
      user_id, real_name, position_name, job_duty, contact_info_masked,
      role_label: index === 0 ? roleLabel(t.id === 1 ? 'admin' : t.id === 4 ? 'team_leader' : 'manager') : '员工',
      role_code: index === 0 ? (t.id === 1 ? 'admin' : t.id === 4 ? 'team_leader' : 'manager') : 'employee'
    }))
    for (const member of members) if (!all.some((p) => p.user_id === member.user_id)) all.push({ ...member, department_name: t.name })
    const manager = members.find((m) => m.user_id === t.manager_id) || null
    return { id: t.id, name: t.name, duty: t.duty, parent_id: t.parent_id, level: t.level, sort_order: t.id * 10, manager_id: t.manager_id, manager_name: manager?.real_name || null, manager_available: !!manager, manager, member_count: members.length, members, children: [] }
  })
  const ref = (id) => {
    const d = departments.find((x) => x.id === id)
    return d ? { id: d.id, name: d.name, duty: d.duty, manager_id: d.manager_id, manager_name: d.manager_name, manager_available: d.manager_available } : null
  }
  for (const d of departments) {
    d.parent = ref(d.parent_id)
    d.children = departments.filter((x) => x.parent_id === d.id).map((x) => ({ id: x.id, name: x.name }))
  }
  const leaders = []
  for (const d of departments) {
    const manager = departments.flatMap((x) => x.members).find((m) => m.user_id === d.manager_id)
    if (!manager || leaders.some((l) => l.user_id === manager.user_id)) continue
    const managed_departments = departments.filter((x) => x.manager_id === manager.user_id).map((x) => ({ id: x.id, name: x.name, parent: x.parent, child_departments: x.children }))
    leaders.push({ ...manager, managed_departments })
  }
  return {
    generated_at: '2026-12-21T12:00:00+08:00', data_mode: 'demo',
    stats: { department_count: departments.length, employee_count: all.length, leader_count: leaders.length, configured_manager_slots: departments.filter((d) => d.manager_available).length },
    departments, leaders, name_to_department_id: Object.fromEntries(departments.map((d) => [d.name, d.id]))
  }
}

const short = (name) => String(name || '').replace(/（演示）$/, '')
export function answerDemoOrg(query, directory = buildDemoDirectory()) {
  const text = String(query || '').trim()
  const depts = directory.departments
  const people = [...new Map(depts.flatMap((d) => d.members).map((p) => [p.user_id, p])).values()]
  const matchedDept = depts.filter((d) => text.includes(d.name) || text.includes(short(d.name))).sort((a, b) => b.name.length - a.name.length)[0]
  const matchedPerson = people.filter((p) => text.includes(p.real_name) || text.includes(short(p.real_name))).sort((a, b) => b.real_name.length - a.real_name.length)[0]
  const reply = (intent, answer_text, matches, citations, suggestions) => ({ intent, answer_text, matches, citations, suggestions, data_mode: 'demo' })
  if (matchedPerson) {
    const dept = depts.find((d) => d.members.some((m) => m.user_id === matchedPerson.user_id))
    const leader = directory.leaders.find((l) => l.user_id === matchedPerson.user_id)
    const managed = leader ? `明确负责：${leader.managed_departments.map((x) => x.name).join('、')}。` : '暂未登记为部门负责人。'
    return reply('person', `${matchedPerson.real_name}是${dept.name}的${matchedPerson.position_name}，职责：${matchedPerson.job_duty}。${managed}这是演示组织数据。`, [{ kind: leader ? 'leader' : 'employee', id: matchedPerson.user_id, name: matchedPerson.real_name, department_name: dept.name, position_name: matchedPerson.position_name, role_label: matchedPerson.role_label, managed_departments: leader ? leader.managed_departments.map((x) => x.name) : [] }], [{ type: 'employee', id: matchedPerson.user_id, name: matchedPerson.real_name }, { type: 'department', id: dept.id, name: dept.name }], [`${short(dept.name)}有哪些成员？`, `${short(dept.name)}的负责人是谁？`])
  }
  if (matchedDept || /(组织|部门|架构|团队|负责人)/.test(text)) {
    const dept = matchedDept || depts[0]
    const childText = dept.children.length ? `下设${dept.children.map((c) => c.name).join('、')}。` : '暂无所辖下级部门。'
    const answer = `${dept.name}的负责人是${dept.manager_name || '暂无'}，部门职责：${dept.duty}${childText}部门成员记录${dept.member_count}人。这是演示组织数据。`
    return reply(matchedDept ? 'department' : 'overview', answer, [{ kind: 'department', id: dept.id, name: dept.name, manager_name: dept.manager_name, member_count: dept.member_count, parent_name: dept.parent?.name || null }], [{ type: 'department', id: dept.id, name: dept.name }], [`${short(dept.name)}有哪些成员？`, `${dept.manager_name ? short(dept.manager_name) : '该部门'}负责哪些部门？`])
  }
  const stats = directory.stats
  return reply('overview', `演示组织共有${stats.department_count}个部门、${stats.employee_count}名成员、${stats.leader_count}位负责人。你可以询问部门负责人、成员或职责。这是演示组织数据。`, depts.slice(0, 4).map((d) => ({ kind: 'department', id: d.id, name: d.name, manager_name: d.manager_name, member_count: d.member_count, parent_name: d.parent?.name || null })), [{ type: 'directory', id: 'overview', name: '演示组织目录' }], ['启航国际教育（演示）的负责人是谁？', '留学规划中心（演示）有哪些成员？'])
}
