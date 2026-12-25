// 组织与负责人：真实数据经工作台会话读取俊杰后端；只有显式启用本页演示时才展示模拟组织。
import { answerDemoOrg, buildDemoDirectory, isOrgDemoMode, setOrgDemoMode } from './org-demo-data.js'

export const ORG_API = '/api/junjie/org/directory'
const STYLE_ID = 'junjie-org-center-style'
const href = new URL('./org-center.css', import.meta.url).href

export function ensureOrgStyle(doc = document) {
  if (!doc?.head || doc.getElementById(STYLE_ID)) return
  const link = doc.createElement('link'); link.id = STYLE_ID; link.rel = 'stylesheet'; link.href = href
  doc.head.append(link)
}

function h(tag, cls = '', ...children) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue
    node.append(child instanceof Node ? child : document.createTextNode(String(child)))
  }
  return node
}
function button(label, cls, onClick, disabled = false) {
  const node = h('button', cls, label); node.type = 'button'; node.disabled = disabled; if (typeof onClick === 'function') node.addEventListener('click', onClick); return node
}
const text = (value, fallback = '暂无') => value === null || value === undefined || String(value).trim() === '' ? fallback : String(value).trim()
const initials = (name) => Array.from(text(String(name || '').replace(/（演示）$/, ''), '?'))[0] || '?'

export function orgCenter(root, ctx = {}) {
  ensureOrgStyle()
  const fullDemo = (() => { try { return localStorage.getItem('junjie.workbench.fullDemo') === '1' } catch { return false } })()
  const state = { loading: true, error: null, directory: null, demo: isOrgDemoMode() || fullDemo, selectedId: null, search: '', query: '', qaLoading: false, qaError: null, qa: null }
  let alive = true

  async function load() {
    if (state.demo) {
      state.loading = false; state.error = null; state.directory = buildDemoDirectory(); paint(); return
    }
    state.loading = true; state.error = null; paint()
    try {
      const data = await ctx.api?.(ORG_API, { signal: ctx.signal })
      if (!alive) return
      if (!data || !Array.isArray(data.departments)) throw new Error('组织目录返回格式异常。')
      state.directory = data; state.loading = false; state.qa = null; state.qaError = null
    } catch (error) {
      if (!alive) return
      state.loading = false; state.directory = null; state.error = error?.message || '读取真实组织目录失败，请稍后重试。'
    }
    paint()
  }

  function toggleDemo() {
    if (fullDemo) return
    state.demo = !state.demo; setOrgDemoMode(state.demo)
    state.search = ''; state.selectedId = null; state.qa = null; state.qaError = null
    load()
  }

  function selected() {
    const list = state.directory?.departments || []
    return list.find((d) => Number(d.id) === Number(state.selectedId)) || list[0] || null
  }

  function deptNode(dept, depth, seen) {
    if (seen.has(Number(dept.id))) return null
    seen.add(Number(dept.id))
    const children = state.directory.departments.filter((d) => Number(d.parent_id) === Number(dept.id))
    const row = button('', `jor-tree-node${Number(selected()?.id) === Number(dept.id) ? ' is-active' : ''}`, () => { state.selectedId = dept.id; paint() })
    row.style.setProperty('--depth', String(Math.min(depth, 4)))
    row.setAttribute('aria-pressed', String(Number(selected()?.id) === Number(dept.id)))
    row.append(h('span', 'jor-tree-dot', String(dept.member_count ?? 0)), h('span', 'jor-tree-label', h('strong', '', text(dept.name)), h('small', '', `负责人：${text(dept.manager_name)}`)))
    return h('div', 'jor-tree-branch', row, ...children.map((c) => deptNode(c, depth + 1, seen)).filter(Boolean))
  }

  function paintTree() {
    const all = state.directory.departments
    const needle = state.search.trim().toLowerCase()
    const rootDepts = all.filter((d) => !d.parent_id || !all.some((x) => Number(x.id) === Number(d.parent_id)))
    let list = rootDepts
    if (needle) {
      const direct = all.filter((d) => [d.name, d.duty, d.manager_name].some((v) => String(v || '').toLowerCase().includes(needle)))
      const ids = new Set(); for (const d of direct) { ids.add(Number(d.id)); let p = d.parent_id; while (p && !ids.has(Number(p))) { ids.add(Number(p)); p = all.find((x) => Number(x.id) === Number(p))?.parent_id } }
      list = [...ids].map((id) => all.find((x) => Number(x.id) === id)).filter((d) => d && (!d.parent_id || !ids.has(Number(d.parent_id))))
      const filtered = new Set(ids)
      const walk = (d, depth, seen) => {
        if (!filtered.has(Number(d.id)) || seen.has(Number(d.id))) return null
        const copy = { ...d, member_count: d.member_count }
        return deptNode(copy, depth, seen)
      }
      // 用过滤后的集合递归，保留命中项的祖先路径。
      const seen = new Set()
      const branch = (d, depth) => {
        if (!filtered.has(Number(d.id)) || seen.has(Number(d.id))) return null
        seen.add(Number(d.id))
        const kids = all.filter((c) => Number(c.parent_id) === Number(d.id))
        const row = button('', `jor-tree-node${Number(selected()?.id) === Number(d.id) ? ' is-active' : ''}`, () => { state.selectedId = d.id; paint() })
        row.style.setProperty('--depth', String(Math.min(depth, 4))); row.append(h('span', 'jor-tree-dot', String(d.member_count ?? 0)), h('span', 'jor-tree-label', h('strong', '', text(d.name)), h('small', '', `负责人：${text(d.manager_name)}`)))
        return h('div', 'jor-tree-branch', row, ...kids.map((c) => branch(c, depth + 1)).filter(Boolean))
      }
      const tree = list.map((d) => branch(d, 0)).filter(Boolean)
      const persons = [...new Map(all.flatMap((d) => (d.members || []).map((p) => [p.user_id, { ...p, dept: d }])).values())].filter((p) => [p.real_name, p.position_name, p.job_duty].some((v) => String(v || '').toLowerCase().includes(needle)))
      return h('div', '', ...(tree.length ? tree : [h('p', 'jor-muted', '没有匹配的部门。')]), persons.length ? h('div', 'jor-person-hits', h('p', 'jor-kicker', `匹配成员 · ${persons.length}`), ...persons.slice(0, 12).map((p) => button(`${p.real_name} · ${p.position_name || '岗位暂无'}`, 'jor-hit', () => { state.selectedId = p.dept.id; paint() }))) : null)
    }
    return h('div', '', ...list.map((d) => deptNode(d, 0, new Set())).filter(Boolean))
  }

  function parentLink(dept) {
    return dept.parent ? button(text(dept.parent.name), 'jor-chip jor-chip-link', () => { state.selectedId = dept.parent.id; paint() }) : h('span', 'jor-muted', '无上级部门')
  }

  function renderDetail() {
    const dept = selected(); const all = state.directory.departments
    if (!dept) return h('div', 'jor-empty', '暂无部门数据')
    const manager = dept.manager || null
    const lead = h('section', 'jor-lead-card')
    lead.append(
      h('div', 'jor-avatar jor-avatar-lg', initials(manager?.real_name || dept.manager_name)),
      h('div', 'jor-lead-copy', h('p', 'jor-kicker', '部门负责人'), h('h3', '', text(manager?.real_name || dept.manager_name, '暂未指定负责人')),
        h('p', 'jor-role-line', text(manager?.position_name, '岗位信息暂无'), h('span', 'jor-sep', '·'), text(manager?.role_label, '内部员工')),
        h('p', 'jor-duty', text(manager?.job_duty || dept.duty)), h('p', 'jor-contact', `工作联系方式（已脱敏）：${text(manager?.contact_info_masked, '暂无')}`))
    )
    const facts = h('div', 'jor-facts')
    facts.append(h('div', '', h('span', '', '负责部门'), h('strong', '', text(dept.name))), h('div', '', h('span', '', '上级部门'), parentLink(dept)), h('div', '', h('span', '', '明确所辖下级'), dept.children?.length ? h('div', 'jor-chips', ...dept.children.map((c) => button(c.name, 'jor-chip jor-chip-link', () => { state.selectedId = c.id; paint() }))) : h('strong', '', '暂无')), h('div', '', h('span', '', '登记成员'), h('strong', '', `${dept.member_count ?? dept.members?.length ?? 0} 人`)))
    const members = h('div', 'jor-members')
    if (!dept.members?.length) members.append(h('p', 'jor-muted jor-muted-box', '该部门暂无登记成员。'))
    for (const person of dept.members || []) {
      members.append(h('article', 'jor-member', h('div', 'jor-member-top', h('div', 'jor-avatar', initials(person.real_name)), h('div', '', h('h4', '', text(person.real_name)), h('p', '', `${text(person.position_name)} · ${text(person.role_label)}`))), h('p', 'jor-member-duty', text(person.job_duty)), h('p', 'jor-contact', `工作联系方式（已脱敏）：${text(person.contact_info_masked, '暂无')}`)))
    }
    const leaders = dept.children?.length ? h('section', 'jor-scope', h('p', 'jor-kicker', '上级部门负责人'), h('p', '', '下级部门负责人只作为组织关系展示；管理日报权限仍由后端按每个启用部门明确指定的负责人判定。')) : null
    return h('div', 'jor-detail', h('div', 'jor-breadcrumb', dept.parent ? [button(text(dept.parent.name), 'jor-crumb', () => { state.selectedId = dept.parent.id; paint() }), ' / ', h('span', '', text(dept.name))] : ['组织根节点 / ', h('span', '', text(dept.name))]), h('div', 'jor-detail-head', h('div', '', h('p', 'jor-kicker', '部门档案'), h('h3', '', text(dept.name)), h('p', 'jor-duty', text(dept.duty))), h('span', 'jor-count-badge', `${dept.member_count ?? dept.members?.length ?? 0} 人`)), lead, facts, h('section', '', h('div', 'jor-section-head', h('h3', '', '团队成员'), h('span', 'jor-muted', '姓名、岗位、职责与脱敏工作联系方式')), members), leaders, h('p', 'jor-footnote', state.demo ? '当前是模拟组织数据，不代表真实公司架构。' : '真实组织目录 · 仅展示已启用部门与正常内部员工，不输出私人手机号或原始通讯录编号。'))
  }

  function askOrg(event) {
    event.preventDefault()
    const q = state.query.trim()
    if (!q || state.qaLoading) return
    state.qaLoading = true; state.qaError = null; state.qa = null; paint()
    const finish = () => { if (alive) { state.qaLoading = false; paint() } }
    if (state.demo) {
      state.qa = answerDemoOrg(q, state.directory); finish(); return
    }
    Promise.resolve(ctx.api?.('/api/junjie/org/assistant-query', { method: 'POST', body: { query: q }, signal: ctx.signal }))
      .then((data) => { if (!alive) return; if (!data || typeof data.answer_text !== 'string') throw new Error('组织问答返回格式异常。'); state.qa = data; finish() })
      .catch((error) => { if (!alive) return; state.qaError = error?.message || '组织问答暂时不可用，请稍后重试。'; finish() })
  }

  function renderQA() {
    const box = h('section', 'jor-qa')
    const input = h('input', ''); input.type = 'text'; input.value = state.query; input.placeholder = '例如：教务与学生服务部的负责人是谁？'; input.maxLength = 500; input.setAttribute('aria-label', '向组织目录提问')
    input.addEventListener('input', (e) => { state.query = e.target.value })
    const submit = h('button', 'jor-btn jor-btn-primary', state.qaLoading ? '查询中…' : (state.demo ? '查询模拟目录' : '查询真实目录')); submit.type = 'submit'; submit.disabled = state.qaLoading
    const form = h('form', 'jor-qa-form', input, submit); form.addEventListener('submit', askOrg)
    box.append(h('div', 'jor-section-head', h('div', '', h('p', 'jor-kicker', '组织问答'), h('h3', '', '直接问组织结构')), h('span', 'jor-muted', state.demo ? '演示问答只匹配内置模拟组织' : '按真实启用部门与负责人确定性查询，不调用通用 AI')), form)
    if (state.qaError) box.append(h('div', 'jor-alert', state.qaError))
    if (state.qa) {
      const result = h('div', 'jor-qa-result', h('span', 'jor-source', state.qa.data_mode === 'demo' ? '演示组织 · 非真实' : '真实组织目录 · 数据库查询'), h('p', '', state.qa.answer_text))
      if (state.qa.citations?.length) result.append(h('div', 'jor-chips', ...state.qa.citations.map((c) => h('span', 'jor-chip', `${c.type === 'department' ? '部门' : c.type === 'employee' ? '人员' : '目录'}：${c.name}`))))
      box.append(result)
    }
    return box
  }

  function paint() {
    if (!alive) return
    const shell = h('section', 'jor')
    const hero = h('header', 'jor-hero', h('div', '', h('p', 'jor-kicker', state.demo ? 'ORGANIZATION · DEMO DIRECTORY' : 'ORGANIZATION · LIVE DIRECTORY'), h('h2', '', '组织与负责人'), h('p', '', state.demo ? (fullDemo ? '正在查看全量演示的内置模拟组织；所有姓名、部门与联系方式均为演示数据，不读取真实员工记录。' : '正在查看内置模拟组织；所有姓名、部门与联系方式均为演示数据。') : '用一张清晰的档案看懂团队：负责人、部门职责、组织关系与脱敏工作联系信息。')),
      h('div', 'jor-hero-actions', ...(fullDemo ? [] : [button(state.demo ? '退出演示 · 查看真实组织' : '演示组织 · 模拟数据', `jor-btn jor-btn-${state.demo ? 'light' : 'ghost'}`, toggleDemo)]), button(fullDemo ? '刷新模拟数据' : '刷新', 'jor-btn jor-btn-light', load)))
    shell.append(hero)
    if (state.demo) shell.append(h('div', 'jor-demo-banner', h('strong', '', fullDemo ? '全量演示标识' : '演示标识'), h('span', '', fullDemo ? '全量演示已开启：组织树、成员与问答均为浏览器内置模拟数据，不读取真实员工记录，也不写数据库。退出全量演示后恢复真实模式。' : '当前组织树、成员与问答均为内置模拟数据，不读取真实员工记录，也不写数据库。其他功能不受此开关影响。')))
    if (state.loading) { shell.append(h('div', 'jor-state', '正在读取组织目录…')); root.replaceChildren(shell); return }
    if (state.error) { shell.append(h('div', 'jor-state', h('strong', '', '组织目录暂不可用'), h('p', '', state.error), button('重新读取', 'jor-btn jor-btn-primary', load))); root.replaceChildren(shell); return }
    const d = state.directory
    const stats = d.stats || {}
    shell.append(h('div', 'jor-stats', [[stats.department_count ?? d.departments.length, '启用部门', state.demo ? '模拟组织中的启用部门' : '组织树中的真实部门'], [stats.employee_count ?? 0, '登记成员', state.demo ? '模拟组织中的演示成员' : '正常内部员工记录'], [stats.leader_count ?? d.leaders?.length ?? 0, '负责人', state.demo ? '模拟指定的部门负责人' : '被明确指定为部门负责人'], [stats.configured_manager_slots ?? 0, '已配置负责人部门', '每个部门分别认定，不自动继承']].map(([value, label, note]) => h('div', 'jor-stat', h('span', '', label), h('strong', '', value), h('small', '', note)))))
    shell.append(renderQA())
    const search = h('input', 'jor-search'); search.type = 'search'; search.value = state.search; search.placeholder = '搜索部门、负责人、成员或岗位'; search.setAttribute('aria-label', '搜索组织目录')
    search.addEventListener('input', (e) => { state.search = e.target.value; paint(); requestAnimationFrame(() => { const again = root.querySelector('.jor-search'); if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length) } }) })
    const tree = h('aside', 'jor-tree', h('div', 'jor-tree-head', h('p', 'jor-kicker', '组织架构'), h('h3', '', '从哪里开始了解？'), search), paintTree())
    shell.append(h('div', 'jor-workspace', tree, h('div', 'jor-detail-wrap', renderDetail())))
    const leaderGrid = h('div', 'jor-leader-grid')
    for (const leader of d.leaders || []) {
      const managed = leader.managed_departments || []
      const card = button('', 'jor-leader-card', () => { if (managed[0]) { state.selectedId = managed[0].id; paint(); root.querySelector('.jor-workspace')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) } })
      card.append(h('div', 'jor-member-top', h('div', 'jor-avatar', initials(leader.real_name)), h('div', '', h('h4', '', text(leader.real_name)), h('p', '', `${text(leader.position_name)} · ${text(leader.role_label)}`))), h('p', 'jor-duty', text(leader.job_duty)), h('div', 'jor-chips', ...managed.map((m) => h('span', 'jor-chip', m.name))))
      leaderGrid.append(card)
    }
    const leaders = h('section', 'jor-leaders', h('div', 'jor-section-head', h('div', '', h('p', 'jor-kicker', '负责人一览'), h('h3', '', '谁在负责哪些部门')), h('span', 'jor-muted', '点击负责人卡片定位其明确负责的部门')), leaderGrid)
    shell.append(leaders)
    root.replaceChildren(shell)
  }

  paint(); load()
  return () => { alive = false }
}
