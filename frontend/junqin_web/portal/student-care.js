import { button, el, link } from './hub-ui.js'
import { icon } from './student-home.js'

const moods = {happy:'开心',good:'舒心',calm:'平静',low:'低落',upset:'难过'}
const reasons = {study:'学业',sleep:'睡眠',friends:'人际',family:'家庭',life:'生活',other:'其他'}
const pad = n => String(n).padStart(2,'0')
const dates = 'psych/me/moods'
const preferences = 'psych/care-preferences'

export function calendarDays(month) {
  if(typeof month!=='string'||!/^20\d{2}-(0[1-9]|1[0-2])$/.test(month)) throw new RangeError('无效月份')
  const [year,mon]=month.split('-').map(Number)
  const leading=(new Date(Date.UTC(year,mon-1,1)).getUTCDay()+6)%7
  const count=new Date(Date.UTC(year,mon,0)).getUTCDate()
  return Array.from({length:Math.ceil((leading+count)/7)*7},(_,i)=>
    i<leading || i>=leading+count ? null : month+'-'+pad(i-leading+1))
}

export function moveMonth(month, step) {
  const [year,mon]=month.split('-').map(Number)
  return new Date(Date.UTC(year,mon-1+step,1)).toISOString().slice(0,7)
}

function face(key) {
  const holder=el('span','','care-face '+key)
  holder.setAttribute('aria-hidden','true')
  const smiles={
    happy:'M11 22 Q18 33 25 22 Z', good:'M12 22 Q18 29 24 22',
    calm:'M14 24 H22',low:'M13 25 Q18 20 23 25',upset:'M12 26 Q18 16 24 26'
  }
  const eyes=key==='happy'?'M9 15q3-6 6 0 M21 15q3-6 6 0':
    key==='upset'?'M9 14l5-2 M22 12l5 2 M11 17v1 M25 17v1':'M11 14v2 M25 14v2'
  const art=icon('sun')
  art.setAttribute('viewBox','0 0 36 36')
  art.querySelector('path').setAttribute('d',eyes+' '+smiles[key])
  holder.append(art)
  return holder
}

function card(column,title,glyph) {
  const panel=el('section','','sd-card care-card')
  const h=el('h2',title)
  h.prepend(icon(glyph))
  const body=el('div','','care-body')
  panel.append(h,body)
  column.append(panel)
  return body
}

function status() {
  const p=el('p','','care-message')
  p.setAttribute('role','status')
  return p
}

function failure(box,retry,error,ctx) {
  if(ctx.signal.aborted||!box.isConnected) return
  if(error.status===401) return ctx.expire()
  box.replaceChildren(el('p',error.reason||'暂时无法读取，请稍后重试。'),button('重新加载',retry,'care-link'))
}

function renderCheckin(ctx,box,data,onSaved) {
  const existing=data.items.find(x=>x.date===data.today)
  let mood=existing?.mood, reason=existing?.reason||null
  const row=el('div','','care-moods')
  row.setAttribute('role','group')
  row.setAttribute('aria-label','选择今天的心情')
  const tags=el('div','','care-tags')
  const message=status()
  const action=button(existing?'更新今日心情':'记录今天的心情',save,'care-submit')
  const controls=[]
  function update() {
    controls.forEach(([b,k,type])=>b.setAttribute('aria-pressed',String((type==='mood'?mood:reason)===k)))
    action.disabled=!mood || (existing?.mood===mood && (existing.reason||null)===reason)
  }
  for(const [k,label] of Object.entries(moods)) {
    const b=button(label,()=>{mood=k; update()},'care-choice')
    b.prepend(face(k))
    row.append(b)
    controls.push([b,k,'mood'])
  }
  for(const [k,label] of Object.entries(reasons)) {
    const b=button(label,()=>{reason=reason===k?null:k; update()},'care-tag')
    tags.append(b)
    controls.push([b,k,'reason'])
  }
  const footer=el('div','','care-controls')
  footer.append(action,el('small','仅本人可见，当天可修改'))
  box.replaceChildren(row,el('p','和什么有关？（选填）','care-prompt'),tags,footer,message)
  update()
  async function save() {
    if(action.disabled) return
    action.disabled=true
    controls.forEach(([b])=>b.disabled=true)
    message.textContent='正在保存…'
    try {
      const saved=await ctx.request(dates,{method:'PUT',body:{date:data.today,mood,reason}})
      if(saved.date!==data.today || saved.mood!==mood || saved.reason!==reason) throw new Error()
      if(box.isConnected) onSaved(saved)
    } catch(error) {
      if(!box.isConnected || ctx.signal.aborted) return
      if(error.status===401) return ctx.expire()
      message.replaceChildren(el('span',error.reason||'保存结果未确认，请刷新核对。'),button('刷新核对',ctx.refresh,'care-link'))
      controls.forEach(([b])=>b.disabled=false)
      update()
    }
  }
}

function drawCalendar(box,data,load) {
  const {month,today,items}=data
  const byDay=new Map(items.map(item=>[item.date,item]))
  const bar=el('div','','care-month')
  function change(step,label) {
    const b=button('',()=>load(moveMonth(month,step)),'care-shift')
    b.setAttribute('aria-label',label)
    b.append(icon('right'))
    return b
  }
  const prev=change(-1,'上个月'),next=change(1,'下个月')
  prev.disabled=month==='2000-01'
  next.disabled=month>=today.slice(0,7)
  const home=button('本月',()=>load(),'care-link')
  home.disabled=month===today.slice(0,7)
  bar.append(prev,el('strong',month.slice(0,4)+' 年 '+Number(month.slice(5))+' 月'),next,home)
  const grid=el('div','','care-days')
  const detail=status()
  detail.classList.add('care-detail')
  for(const day of '一二三四五六日') grid.append(el('span',day,'care-weekday'))
  function show(item) {
    detail.replaceChildren(face(item.mood),el('span',Number(item.date.slice(5,7))+' 月 '+Number(item.date.slice(8))+
      ' 日 · '+moods[item.mood]+(item.reason?' · '+reasons[item.reason]:'')))
    grid.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.day===item.date)))
  }
  for(const date of calendarDays(month)) {
    if(!date) { grid.append(el('span')); continue }
    const item=byDay.get(date)
    const label=String(Number(date.slice(8)))
    const cell=item?button(label,()=>show(item),'care-day filled'):el('span',label,'care-day')
    if(item) {
      cell.dataset.day=date
      cell.setAttribute('aria-label',date+' '+moods[item.mood])
      cell.append(face(item.mood))
    }
    if(date===today) cell.setAttribute('aria-current','date')
    if(date>today) cell.classList.add('future')
    grid.append(cell)
  }
  if(items.length) show(items.at(-1))
  else detail.textContent=month===today.slice(0,7)?'还没有记录，今天可以从一个表情开始。':'这个月没有打卡记录。'
  box.replaceChildren(bar,grid,detail)
}

function mountCalendar(ctx,checkin,calendar,zones) {
  let current, generation=0
  const hint=el('small','','care-date')
  checkin.parentElement.querySelector('h2').append(hint)
  const saved=status()
  checkin.after(saved)
  async function load(month) {
    const seq=++generation
    calendar.replaceChildren(el('p','正在读取日历…'))
    try {
      const data=await ctx.request(dates+(month?'?month='+month:''))
      if(seq!==generation||!calendar.isConnected) return
      if(!month || data.today!==current?.today) {
        if(month) return load()
        current=data
        hint.textContent=(zones[data.timezone]||data.timezone)+' · '+data.today.slice(5).replace('-',' / ')
        renderCheckin(ctx,checkin,current,save)
      }
      drawCalendar(calendar,data,load)
    } catch(error) {
      if(seq!==generation) return
      if(!current) checkin.replaceChildren(el('p','暂时无法读取今日打卡。'))
      failure(calendar,()=>load(month),error,ctx)
    }
  }
  function save(item) {
    generation++
    current.items=[...current.items.filter(x=>x.date!==item.date),item]
    renderCheckin(ctx,checkin,current,save)
    drawCalendar(calendar,current,load)
    saved.textContent='已保存，今天的心情已记入日历。'
  }
  load()
}

function choice(title,name,options,value) {
  const label=el('label',title)
  const select=el('select')
  select.name=name
  for(const [key,text] of Object.entries(options)) {
    const option=el('option',text)
    option.value=key
    select.append(option)
  }
  select.value=String(value)
  label.append(select)
  return label
}

function mountPreferences(ctx,box,zones) {
  const hours=Object.fromEntries(Array.from({length:24},(_,i)=>[i,pad(i)+':00']))
  async function load() {
    try {
      const prefs=await ctx.request(preferences)
      if(box.isConnected) draw(prefs)
    } catch(error) { failure(box,load,error,ctx) }
  }
  function draw(prefs) {
    const form=el('form','','care-settings')
    const message=status()
    const check=el('input')
    check.type='checkbox'
    check.checked=prefs.use_scores
    const allow=el('label','允许关怀建议参考我的成绩','care-permission')
    allow.prepend(check)
    const start=prefs.quiet_start??0,end=prefs.quiet_end??0
    const tip=el('small')
    const skip=button(prefs.skipping_today?'恢复今日关怀':'跳过今日关怀',()=>save(true),'care-link')
    const submit=button('保存设置',()=>save(false),'care-submit')
    const footer=el('div','','care-controls')
    footer.append(submit,skip)
    form.append(choice('关怀频率','mode',{normal:'常规',weekly:'每周',paused:'暂停'},prefs.mode),
      choice('所在时区','timezone',zones,prefs.timezone),choice('勿扰开始','quiet_start',hours,start),
      choice('勿扰结束','quiet_end',hours,end),tip,allow,footer,message)
    const value=key=>form.elements.namedItem(key).value
    function update() {
      const from=Number(value('quiet_start')),until=Number(value('quiet_end'))
      tip.textContent=from===until?'起止时间相同，未开启勿扰。':'按所选时区，'+hours[from]+' 至'+(from>until?'次日 ':' ')+hours[until]+' 暂停日常关怀。'
      skip.disabled=value('mode')==='paused'
    }
    form.onchange=update
    form.onsubmit=e=>e.preventDefault()
    box.replaceChildren(form)
    update()
    const enabled=prefs.recall_enabled && prefs.mode!=='paused'
    if(prefs.recall_days) box.append(el('small',enabled?'连续 '+prefs.recall_days+' 天无互动后，系统会按关怀设置检查是否发送问候。':'当前未开启定时问候。开启后，系统会在连续 '+prefs.recall_days+' 天无互动时检查是否发送问候。','care-recall'))
    async function save(onlySkip) {
      const payload=onlySkip?{skip_today:!prefs.skipping_today}:{
        mode:value('mode'),timezone:value('timezone'),quiet_start:Number(value('quiet_start')),
        quiet_end:Number(value('quiet_end')),use_scores:check.checked}
      if(onlySkip && (value('timezone')!==prefs.timezone||value('mode')!==prefs.mode ||
          Number(value('quiet_start'))!==start || Number(value('quiet_end'))!==end || check.checked!==prefs.use_scores)) {
        message.textContent='请先保存更改，再调整今日关怀。'
        return
      }
      for(const field of form.elements) field.disabled=true
      message.textContent='正在保存…'
      try {
        const result=await ctx.request(preferences,{method:'PUT',body:payload})
        if(!box.isConnected) return
        if(result.timezone!==prefs.timezone) { ctx.refresh(); return }
        draw(result)
        box.querySelector('.care-message').textContent=onlySkip?
          (result.skipping_today?'今天已跳过日常关怀。':'已恢复今日关怀。'):'关怀设置已保存。'
      } catch(error) {
        if(error.status===401) return ctx.expire()
        message.textContent=error.reason||'保存结果未确认，请刷新核对。'
        for(const field of form.elements) field.disabled=false
        update()
      }
    }
  }
  load()
}

export function renderCare(ctx,zones) {
  const {main,side}=ctx.layout
  const checkin=card(main,'今天心情怎么样？','sun')
  const calendar=card(side,'心情日历','calendar')
  const support=card(main,'给你的小建议','moon')
  const prefs=card(side,'关怀设置','bell')
  const help=card(main,'支持与帮助','user')
  for(const b of [checkin,prefs,support]) b.append(el('p','正在读取…'))
  const links=el('div','','care-controls')
  const chat=link('和 AI 管家聊聊','#student/butler')
  chat.className='care-submit'
  const teacher=link('联系老师','#student/butler')
  teacher.className='care-link'
  teacher.onclick=event=>{
    if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey) return
    if(!ctx.conversation.draft?.trim()) ctx.conversation.draft='转人工，我想联系老师。'
  }
  links.append(chat,teacher)
  help.append(links,el('p','联系老师时，请在对话框确认并发送转人工请求。心情打卡不会自动发送给老师。'))
  const notice=el('p','如有紧急危险，请直接联系当地紧急服务。','care-notice')
  help.append(notice)
  async function overview() {
    try {
      const data=await ctx.request('psych/me/overview')
      if(!support.isConnected) return
      const list=el('ul')
      for(const text of data.suggestions||[]) list.append(el('li',text))
      support.replaceChildren(list.children.length?list:el('p','暂时没有新建议，可以和管家聊聊。'))
      if(data.has_pending_support) support.prepend(el('p','已有支持请求正在处理中。'))
      const history=(data.recent_records||[]).filter(row=>row.self_report)
      if(history.length) {
        const disclosure=el('details','','care-history')
        disclosure.append(el('summary','查看近期自述'))
        // 折叠时移除原文，不把聊天分析或自述映射为本人打卡。
        disclosure.ontoggle=()=>{
          disclosure.querySelector('div')?.remove()
          if(!disclosure.open) return
          const rows=el('div')
          for(const row of history) {
            const text=el('p',row.self_report)
            text.translate=false
            rows.append(el('small',row.record_date),text)
          }
          disclosure.append(rows)
        }
        support.append(disclosure)
      }
      if(data.notice) notice.textContent=data.notice
      const resource=data.resources?.find(item=>item.desc)
      if(resource) notice.textContent=resource.desc+' AI 无法替代专业咨询或紧急救援。'
    } catch(error) { failure(support,overview,error,ctx) }
  }
  overview()
  mountCalendar(ctx,checkin,calendar,zones)
  mountPreferences(ctx,prefs,zones)
}
