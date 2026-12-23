// Display-only projections. Keep the original records for all edits and confirmations.
export function reminderText(enabled, days) {
  if (!enabled) return '未开启提醒'
  const valid = [...new Set(Array.isArray(days) ? days.filter(n => Number.isInteger(n) && n >= 0) : [])]
  const ahead = valid.filter(n => n > 0).sort((a,b) => b-a)
  const parts = ahead.length ? ['提前'+ahead.join('、')+'天'] : []
  if (valid.includes(0)) parts.push('当天')
  return parts.join('及') || '已开启提醒'
}

export function dateParts(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})[ T](\d\d:\d\d)(?::(\d\d))?$/.exec(value || '')
  if (!match) return null
  const [,year,month,day,clock,seconds] = match
  const date = new Date(year+'-'+month+'-'+day+'T00:00:00Z')
  if (Number.isNaN(+date) || date.getUTCDate() !== +day) return null
  return {
    day, month:+month+'月', date:year+'年'+(+month)+'月'+(+day)+'日',
    weekday:'星期'+'日一二三四五六'[date.getUTCDay()],
    clock:clock+(seconds && seconds !== '00' ? ':'+seconds : '')
  }
}

export function deadlineHint(row) {
  if (row.status === 'done') return '已完成'
  if (row.is_overdue || row.status === 'missed') return '已逾期'
  const left = row.days_left
  if (!Number.isInteger(left)) return row.status_label
  return left === 0 ? '今天' : left === 1 ? '明天' : left > 1 ? '还剩 '+left+' 天' : '已逾期'
}

export function recordView(row, category, labels, display) {
  const fields = {...row}, meta = {}, highlights = []
  const take = key => {
    const value = fields[key]
    delete fields[key]
    return value
  }
  const first = keys => keys.find(k => (typeof labels[k] === 'string') && typeof row[k]==='string' && row[k].trim())
  const titleKey = first(['title','target_school','course_name','item_name','interest_type','exam_name','service_name',
    'school','guardian_name','subject','name','question','core_theme','user_name','service_type'])
  const statusKey = first(['status','stage','payment_status','state','verify_status','authorization_status'])
  let title = titleKey ? take(titleKey) : ''
  let status = statusKey ? row[statusKey+'_label'] || row[statusKey] : ''
  if (statusKey) take(statusKey)
  const add = (icon,label,text) => {
    if (text !== undefined && text !== null && text !== '') highlights.push({icon,label,text})
  }
  let calendar, metric
  if (row.deadline_type && row.deadline) {
    calendar = dateParts(row.deadline)
    if (calendar) {
      calendar.label = row.deadline_type === 'exam' ? '考试时间' : '截止时间'
      calendar.hint = deadlineHint(row)
      take('deadline')
      take('days_left')
      if (calendar.hint === status) status = ''
    }
    add('doc', row.deadline_type === 'exam' ? '考试须知' : '事项说明', take('description'))
    if (typeof row.reminder_enabled === 'boolean') {
      add('bell','提醒安排',reminderText(take('reminder_enabled'),take('reminder_days')))
    }
    if (row.exam_name === title) take('exam_name')
  } else if (category === '申请院校') {
    add('check','当前进展',take('progress_detail'))
    add('clock','下一步',take('next_action'))
  } else if (row.progress_label && row.interest_type) {
    title = [take('intended_country'),title].filter(Boolean).join(' · ')
    status = ''
    add('check','最新进度',take('progress_label'))
    if (row.progress_time) add('clock','更新时间',take('progress_time'))
    if (row.progress_history?.length) take('progress_history').forEach(entry =>
      add('clock',entry.progress_time,entry.progress_label))
  } else if (category === '课程成绩' && row.score != null) {
    metric = {label:'课程成绩', value:display(take('score'))+' 分'}
  } else if (category === '费用明细' && row.amount != null) {
    const currency = take('currency'), amount = take('amount')
    const formatted = /^-?\d+(\.\d{1,2})?$/.test(String(amount)) && Number.isSafeInteger(Math.trunc(+amount))
      ? Number(amount).toLocaleString('zh-CN',{maximumFractionDigits:2}) : amount
    metric = {label:'金额',value:[currency==='CNY'?'¥':currency,formatted].filter(v=>v!=null).join(' ')}
  }
  for (const key of ['student_name','country','deadline_type','create_time','update_time']) {
    if (key === 'country' && !row.deadline_type) continue
    if (row[key]) {
      meta[key]=take(key)
      if (row[key+'_label']) meta[key+'_label']=row[key+'_label']
    }
  }
  const groups=[]
  for (const [key,items] of Object.entries(fields)) {
    if (!Array.isArray(items) || !items.length || !items.every(item=>item && typeof item==='object')) continue
    if (typeof labels[key] !== 'string') continue
    groups.push({label:labels[key],items:take(key)})
  }
  return {title, status, fields, meta, calendar, highlights, metric, groups}
}
