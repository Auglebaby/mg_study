/** 各服务未带时区的日期沿用教务端北京时间，纯日期按当日结束计。 */
const day = 86400000
const offset = 8 * 3600000

export function timeInfo(value, now = Date.now()) {
  const raw = String(value || '').trim().replace(' ', 'T')
  const dateOnly = /^\d{4}-\d\d-\d\d$/.test(raw)
  const instant = Date.parse(dateOnly ? raw + 'T23:59:59.999+08:00' :
    /(?:Z|[+-]\d\d:?\d\d)$/i.test(raw) ? raw : raw + '+08:00')
  if (!Number.isFinite(instant)) return { label:'', days:Infinity, instant:Infinity, overdue:false }
  const days = Math.floor((instant+offset)/day) - Math.floor((now+offset)/day)
  const local = new Date(instant+offset).toISOString()
  const date = local.slice(5,10).replace('-','/')
  const hour = dateOnly ? '' : ' ' + local.slice(11,16)
  const when = days === 0 ? '今天' : days === 1 ? '明天' : date
  const overdue = instant < now
  return { instant, days, date, hour, overdue, label:overdue ? '已逾期 · '+when+hour : when+hour+(hour?' 截止':'截止') }
}

function urgency(item) {
  const t = item.time
  return t.overdue ? 0 : t.days === 0 ? 1 : t.days === 1 ? 2 : 3
}

export function taskOrder(a,b) {
  return urgency(a)-urgency(b) || a.priority-b.priority || a.time.instant-b.time.instant ||
    a.rank-b.rank || String(a.row.id).localeCompare(String(b.row.id),'en',{numeric:true})
}

export function badgeText(tasks, notices, partialTasks = false) {
  const total = (tasks ?? 0) + (notices ?? 0)
  if (total > 99) return '99+'
  if (partialTasks || tasks == null || notices == null) return total ? total + '+' : '!'
  return total ? String(total) : ''
}

export function taskCountLabel(items,failed) {
  if (!failed.length) return String(items.length)
  return items.length ? '已读取 '+items.length : '—'
}

export async function collectTasks(sources, now = Date.now()) {
  const results = await Promise.allSettled(sources.map(async (source,rank) => {
    const data = await source.load()
    const rows = data?.items ?? data
    if (!Array.isArray(rows)) throw new TypeError('待办格式异常')
    const seen = new Set()
    return rows.filter(row => {
      if (!source.include(row)) return false
      if (row.id == null) return true
      if (seen.has(String(row.id))) return false
      seen.add(String(row.id))
      return true
    }).map(row => ({
      row, source, rank, time:timeInfo(row.deadline || row.due_at || row.due_time, now),
      priority:({urgent:0,high:1,normal:2,low:3})[row.priority] ?? 2
    }))
  }))
  const items = [], failed = []
  results.forEach((r,i) => {
    if (r.status === 'fulfilled') items.push(...r.value)
    else failed.push(sources[i].name)
  })
  return { items:items.sort(taskOrder), failed }
}

export function groupSummary(items) {
  const overdue = items.filter(item=>item.time.overdue).length
  return { overdue, attention:items.filter(item=>urgency(item)<3).length }
}
