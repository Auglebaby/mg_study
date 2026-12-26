import { navigationItems, navGlyph } from './student-nav.js'
import { el, button, link, heading, errorNote } from './hub-ui.js'
import Mascot from './mascot-adapter.js'
import { collectTasks, groupSummary, timeInfo, taskCountLabel, badgeText } from './student-tasks.js'

const paths = {
  bell:'M18 9a6 6 0 0 0-12 0c0 6-3 6-3 8h18c0-2-3-2-3-8M10 20q2 3 4 0M12 2v1',
  calendar:'M4 5h16q1 0 1 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 1-2ZM7 3v4m10-4v4M3 10h18M8 14h1m3 0h1m3 0h1m-9 3h1m3 0h1',
  right:'M9 5l7 7-7 7', arrow:'M3 12h17m-7-7 7 7-7 7',
  doc:'M14 2H6a2 2 0 0 0-2 2v16q0 2 2 2h12q2 0 2-2V8ZM14 2v6h6M8 12h8M8 16h6',
  upload:'M12 16V3M7 8l5-5 5 5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  mail:'M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM3 7l9 7 9-7',
  tick:'M5 12l5 5L20 6',folder:'M2 7V5q0-1 2-1h5l2 3h9q2 0 2 2v9q0 2-2 2H4q-2 0-2-2ZM3 10h18',
  home:'M3 10l9-8 9 8v10q0 1-1 1h-5v-7H9v7H4q-1 0-1-1Z',
  school:'M2 9l10-6 10 6-10 5ZM6 12v5q6 5 12 0v-5m3-2v6',
  grid:'M4 3h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V4q0-1 1-1ZM14 3h6v7h-6zM3 14h7v7H3zM14 14h7v7h-7z',
  user:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21q0-7 8-7t8 7',
  coin:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9 8l3 4 3-4m-6 5h6m-3 0h6m-3 0v4',
  sun:'M2 17h20M7 20h10M6 17a6 6 0 0 1 12 0M2 12l1 1m2-6 2 2m5-6v4m7 0-2 2m5 3-1 1',
  moon:'M20 15a9 9 0 0 1-11-12 9 9 0 1 0 11 12Z'
}
export function icon(key) {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns,'svg')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('aria-hidden','true')
  svg.classList.add('sd-icon')
  const path = document.createElementNS(ns,'path')
  path.setAttribute('d',paths[key])
  svg.append(path)
  return svg
}
export function schoolMark(school,index) {
  const n=['曼彻斯特大学','爱丁堡大学','格拉斯哥大学'].indexOf(school)
  if(n===-1) {
    const mark=el('span','','sd-shield sd-tone'+index%3)
    mark.append(icon('school'))
    return mark
  }
  const ns='http://www.w3.org/2000/svg'
  const svg=document.createElementNS(ns,'svg')
  svg.classList.add('sd-emblem')
  svg.setAttribute('aria-hidden','true')
  svg.setAttribute('viewBox','0 0 46 52')
  const use=document.createElementNS(ns,'use')
  use.setAttribute('href','./student-emblems.svg#school'+n)
  svg.append(use)
  return svg
}
function owl() {
  const holder = el('span','','sd-owl')
  new Mascot().mount(holder)
  return holder
}
function page(key, text, cls='') {
  const a = link(text,'#student/'+key)
  a.className=cls
  return a
}

export function mountHomeNav(center, navigation, links, signal, current='overview') {
  const user = document.querySelector('#user')
  const mast = user.parentElement
  const nav = el('nav','','sd-tabs')
  nav.setAttribute('aria-label','学生中心')
  const services = el('dialog','','sd-services')
  services.setAttribute('aria-label','学生服务')
  services.append(el('h2','学生服务'),button('关闭',()=>services.close(),'sd-close'))
  const items=navigationItems(navigation,links,current)
  function navLink({key,title,active}) {
    const anchor=page(key,title)
    anchor.prepend(navGlyph(key))
    if(active) anchor.setAttribute('aria-current','page')
    return anchor
  }
  nav.append(...items.desktop.map(navLink))
  services.append(...items.services.map(navLink))
  services.addEventListener('click',event=>{
    if(event.target.closest('a')) services.close()
  })
  // 横屏扩大为桌面布局时解除模态，不让隐藏的服务菜单挡住页面。
  const wide=matchMedia('(min-width:901px)')
  wide.addEventListener('change',()=>{if(wide.matches && services.open) services.close()},{signal})
  const quick = button('校园快捷菜单',()=>{
    services.close()
    const trigger = document.querySelector('#owl')
    trigger?.dispatchEvent(new Event('open-shortcuts'))
    trigger?.focus({preventScroll:true})
  },'sd-quick')
  services.append(quick)
  const mobile = el('nav','','sd-mobile')
  mobile.setAttribute('aria-label','学生移动导航')
  const start = page('overview','首页')
  const app = page('applications','申请')
  const ask = page('butler','AI 管家','sd-ask-tab')
  const more = button('服务',()=>services.showModal(),'')
  more.setAttribute('aria-haspopup','dialog')
  const selected=({overview:start,applications:app,services:more})[items.mobileKey]
  selected.setAttribute('aria-current','page')
  if(selected!==more) selected.onclick=event=>{event.preventDefault();window.scrollTo(0,0)}
  const me = link('我的','#account')
  start.prepend(icon('home'))
  app.prepend(icon('school'))
  ask.prepend(owl())
  more.prepend(icon('grid'))
  me.prepend(icon('user'))
  mobile.append(start,app,ask,more,me)
  center.append(mobile,services)

  const inbox=el('div','','sd-inbox')
  const panel=el('div','','sd-inbox-panel')
  panel.id='student-inbox'
  const badge=el('span','','sd-bell-count')
  badge.setAttribute('aria-hidden','true')
  const bell=button('',()=>toggleInbox(panel.hidden),'sd-bell')
  bell.setAttribute('aria-controls',panel.id)
  bell.append(icon('bell'),badge)
  function toggleInbox(open) {
    panel.hidden=!open
    bell.setAttribute('aria-expanded',String(open))
  }
  function jump(selector) {
    toggleInbox(false)
    const focus=()=>{
      const target=document.querySelector('.student-home '+selector)
      if(!target)return
      target.focus({preventScroll:true})
      target.scrollIntoView({block:'center'})
    }
    if(current==='overview')return focus()
    // 等门户处理完路由和顶部滚动，再定位新挂载的列表。
    window.addEventListener('hashchange',()=>{
      if(location.hash==='#student/overview')requestAnimationFrame(focus)
    },{once:true})
    location.hash='student/overview'
  }
  function category(title,selector) {
    const entry=button(title,()=>jump(selector),'sd-inbox-entry')
    const count=el('b','…')
    entry.append(count,icon('right'))
    panel.append(entry)
    return count
  }
  const tasks=category('我的待办','.sd-queue')
  const notices=category('站内通知','.sd-news')
  const retry=button('重新加载',()=>{},'sd-inbox-entry')
  function updateBell(taskTotal,noticeTotal,partialTasks=false,refresh) {
    const loading=taskTotal===undefined && noticeTotal===undefined
    const missing=loading?'…':'—'
    tasks.textContent=partialTasks?(taskTotal?taskTotal+'+':missing):(taskTotal??missing)
    notices.textContent=noticeTotal??missing
    badge.textContent=loading?'…':badgeText(taskTotal,noticeTotal,partialTasks)
    const incomplete=partialTasks || taskTotal==null || noticeTotal==null
    const label='我的待办 · '+tasks.textContent+' · 站内通知 · '+notices.textContent
    const total=incomplete?(loading?'正在读取':badge.textContent):taskTotal+noticeTotal
    bell.setAttribute('aria-label',total+' · '+label)
    bell.title=label
    retry.remove()
    if(!loading && incomplete && refresh) {
      retry.onclick=()=>{bell.focus();refresh()}
      panel.append(retry)
    }
  }
  updateBell()
  toggleInbox(false)
  inbox.append(bell,panel)
  document.addEventListener('click',e=>{
    if(!panel.hidden && !inbox.contains(e.target))toggleInbox(false)
  },{signal})
  inbox.addEventListener('focusout',e=>{
    if(e.relatedTarget && !inbox.contains(e.relatedTarget))toggleInbox(false)
  })
  inbox.addEventListener('keydown',e=>{
    if(e.key==='Escape' && !panel.hidden){toggleInbox(false);bell.focus()}
  })
  const external=navGlyph('external')
  user.querySelector(':scope > button.secondary')?.append(external)
  mast.insertBefore(nav,user)
  user.prepend(inbox)
  const menu=user.querySelector('details div')
  const shortcut=button('校园快捷菜单',()=>{
    menu.parentElement.open=false
    quick.click()
  },'')
  menu?.append(shortcut)
  signal.addEventListener('abort',()=>{
    nav.remove()
    external.remove()
    inbox.remove()
    shortcut.remove()
  },{once:true})
  return updateBell
}

function titlePair(title, sub) {
  const box=el('span','','sd-info')
  box.append(el('b',title))
  if (sub) box.append(el('small',sub))
  return box
}

function card(root, title, cls, target, actionTitle) {
  const panel=el('section','','sd-card '+cls)
  const header=el('div','','sd-head')
  const name=el('h2',title)
  const list=el('div','','sd-list')
  list.append(el('p','正在读取…'))
  header.append(name)
  if (target) {
    const a=page(target,actionTitle,'sd-more')
    a.append(icon('right'))
    header.append(a)
  }
  panel.append(header,list)
  root.append(panel)
  return {panel,list,header,name}
}

function welcome(root,profile) {
  const hero=el('div','','sd-hero')
  const now=new Date()
  const hour=Number(new Intl.DateTimeFormat('en-GB',{hour:'2-digit',hourCycle:'h23',timeZone:'Asia/Shanghai'}).format(now))
  const date=el('time',new Intl.DateTimeFormat('zh-CN',{dateStyle:'full',timeZone:'Asia/Shanghai'}).format(now))
  date.prepend(icon('calendar'))
  const greeting = hour<6?'夜深了':hour<12?'早上好':hour<14?'中午好':hour<18?'下午好':'晚上好'
  const name=profile.real_name || '同学'
  const title=el('h1',greeting+'，'+name)
  title.append(icon(hour<6||hour>=18?'moon':'sun'))
  const brief=el('div','正在整理你的待办…','sd-brief')
  brief.setAttribute('role','status')
  const ask=page('butler','问问 AI 留学管家','sd-ask')
  ask.prepend(owl())
  ask.append(icon('arrow'))
  const actions=el('div','','sd-welcome-links')
  const care=page('care','心理关怀','sd-care-link')
  care.prepend(icon('sun'))
  actions.append(ask,care)
  hero.append(date,title,brief,actions)
  root.append(hero)
  // 只给跳转后的标题提供焦点目标，避免刷新待办时抢走输入焦点。
  title.tabIndex=-1
  return brief
}

function notice(list, text) { list.append(el('p',text,'sd-empty')) }
function amount(row) {
  const value = row.amount ?? row.final_amount
  if (value == null || !Number.isFinite(Number(value))) return ''
  const currency = row.currency || ''
  if (!/^[A-Z]{3}$/.test(currency)) return String(value)
  return new Intl.NumberFormat('zh-CN',{style:'currency',currency}).format(Number(value))
}

function taskButton(item, inspect, first) {
  const {row, source, time} = item
  const [glyph, colour, label] = ({
    文书:['doc','rust','去确认'],交付物:['folder','mint','去验收'],合同:['doc','blue','去核对'],
    费用:['coin','gold','去核对'],任务:['upload','mint','去处理'],待办:['mail','blue','查看'],
    截止日:['calendar','rust','查看']
  })[source.name]
  const title=heading(row,source.name)
  const ops=source.actions(row).filter(Boolean)
  const b=button('',()=>inspect(b,title,row,ops),'sd-row sd-task')
  const mark=el('span','','sd-badge '+colour)
  mark.append(icon(row.task_type==='recommendation'?'mail':glyph))
  const fee=source.name==='费用'||source.name==='合同'
  const sub=fee ? [source.name,amount(row),row.id!=null?'单号 '+row.id:''].filter(Boolean).join(' · ')
    : [row.target_school || (source.name==='截止日'?row.deadline_type_label:source.name),row.version_no?'第 '+row.version_no+' 版':''].filter(Boolean).join(' · ')
  const due=el('span',time.label,'sd-due'+(time.days<2?' sd-hot':''))
  if(row.target_school && time.label) due.prepend(el('span',row.target_school+' · ','sd-inline-school'))
  const verb=({material:'去上传',recommendation:'去核对'})[row.task_type]||label
  const act=el('span',ops.length?verb:'查看','sd-go'+(first?' sd-main':''))
  b.append(mark,titlePair(title,sub),due,act)
  return b
}

function drawQueue(card,brief,items,failed,inspect,refresh) {
  const {list,name,header}=card
  const {attention,overdue}=groupSummary(items)
  list.replaceChildren()
  brief.replaceChildren()
  if (!items.length) {
    const text=failed.length?'暂时无法确认待办总数。':'当前没有待处理的事项。'
    brief.append(text)
    if (!failed.length) notice(list,text)
  } else {
    brief.append(failed.length?'已读取 ':'你有 ',el('strong',items.length+' 项待办'))
    if (attention) {
      const sub=el('span','','sd-attention')
      sub.append(el('em',(overdue||attention)+' 项'),overdue?'已逾期。':'将在今明两天截止。')
      brief.append('，',sub)
    } else brief.append('，请及时查看。')
  }
  name.append(el('span',taskCountLabel(items,failed),'sd-count'))
  const toggle=button('查看全部',()=>draw(!expanded),'sd-more')
  let expanded=false
  function draw(all) {
    expanded=all
    toggle.setAttribute('aria-expanded',String(all))
    toggle.replaceChildren(all?'收起':'查看全部',icon('right'))
    list.replaceChildren(...(all?items:items.slice(0,3)).map((item,i)=>taskButton(item,inspect,i===0)))
    if(failed.length) errorNote(list,{reason:failed.join('、')+'暂时无法读取。'},refresh)
  }
  if (items.length>3) header.append(toggle)
  if (items.length || failed.length) draw(false)
}

function renderJourney(card,life,inspect) {
  if(!life?.stages?.length) throw new Error()
  const current=life.stages.findIndex(s=>s.code===life.current_stage)
  const list=el('ol')
  life.stages.forEach((stage,i)=>{
    const li=el('li','','sd-phase'+(i<current?' sd-done':''))
    const mark=el('span','','sd-dot')
    if(i<current)mark.append(icon('tick'))
    else mark.textContent=String(i+1)
    if(i===current)li.setAttribute('aria-current','step')
    li.append(mark,el('span',stage.label))
    list.append(li)
  })
  const buttonDetails=button('阶段详情',()=>inspect(buttonDetails,'留学旅程',{
    stage:life.current_stage_label,stage_explanation:life.stage_explanation,update_time:life.update_time
  }),'sd-more')
  buttonDetails.append(icon('right'))
  card.header.append(buttonDetails)
  const info=el('div','','sd-stage')
  info.append(icon('folder'),el('span',life.stage_explanation||life.current_stage_label||'当前阶段待确认'))
  card.list.replaceChildren(list,info)
}

function makeTaskSources(sources,read) {
  return sources.map(([name,path,include,actions])=>({name,load:()=>read(path),include,actions}))
}
async function homeNotices(read,visible) {
  const data=await read('/api/junqin/notifications')
  return (data?.items??data).filter(visible)
}

// 同一登录短暂复用两个数字，不保存业务明细。总览和业务写入后始终重读。
const headerCounts=new WeakMap()
async function updateCounts(ctx,tasks,notices,alive) {
  ctx.updateBell?.()
  const [todo,news]=await Promise.allSettled([tasks,notices])
  if(!alive())return
  const taskTotal=todo.status==='fulfilled'?todo.value.items.length:null
  const partialTasks=todo.status==='fulfilled' && todo.value.failed.length>0
  const noticeTotal=news.status==='fulfilled'?news.value.length:null
  if(!partialTasks && taskTotal!=null && noticeTotal!=null) {
    headerCounts.set(ctx.profile,{tasks:taskTotal,notices:noticeTotal,time:Date.now()})
  } else headerCounts.delete(ctx.profile)
  ctx.updateBell?.(taskTotal,noticeTotal,partialTasks,ctx.refresh)
}

export function loadHeaderCounts(ctx,sources,root) {
  const counts=headerCounts.get(ctx.profile)
  if(counts && Date.now()-counts.time<30000)return ctx.updateBell?.(counts.tasks,counts.notices)
  const alive=()=>!ctx.signal.aborted && root.isConnected
  updateCounts(ctx,collectTasks(makeTaskSources(sources,ctx.request)),homeNotices(ctx.request,ctx.publicMessage),alive)
}

export function invalidateHeaderCounts(profile) {
  headerCounts.delete(profile)
}

// 所有卡片共用本轮请求。写入完成后沿用原详情组件的 refresh，重新读取服务端状态。
export function renderHome(root,ctx,inspect,sources) {
  const {request,signal,refresh,publicMessage}=ctx
  root.classList.add('sd-grid')
  const tools=root.querySelector('.hub-tools')
  const brief=welcome(root,ctx.profile)
  const queue=card(root,'我的待办','sd-queue')
  const schools=card(root,'我的申请','sd-schools','applications','全部申请')
  const journey=card(root,'留学旅程','sd-journey')
  const team=card(root,'我的服务团队','sd-team','applications','查看分工')
  const dates=card(root,'重要日期','sd-dates','academic','学业与考务')
  const news=card(root,'站内通知','sd-news')
  queue.panel.tabIndex=news.panel.tabIndex=-1
  const changes=card(root,'申请动态','sd-events','progress','申请进度')
  if(tools)root.append(tools)
  const alive=()=>!signal.aborted && queue.panel.isConnected
  const cache=new Map()
  function read(path) {
    if(!cache.has(path))cache.set(path,request(path).catch(err=>{
      if(err.status===401 && path.startsWith('/api/junqin/') && alive())ctx.expire()
      throw err
    }))
    return cache.get(path)
  }
  async function fill(dest,path,render) {
    try {
      const data=await read(path)
      if(!alive())return
      dest.list.replaceChildren()
      render(data)
    } catch(err) {
      if(!alive())return
      dest.list.replaceChildren()
      errorNote(dest.list,err,refresh)
    }
  }
  function entries(data) {
    const records=data?.items??data
    if(!Array.isArray(records))throw new Error()
    return records
  }
  function showRows(dest,records,empty,build,preview=records.slice(0,3)) {
    if(!records.length)return notice(dest.list,empty)
    const render=all=>{
      dest.list.replaceChildren(...(all?records:preview).map(build))
    }
    if(records.length>preview.length){
      let expanded=false
      const toggle=button('展开全部 '+records.length+' 项',()=>{
        expanded=!expanded
        render(expanded)
        toggle.textContent=expanded?'收起':'展开全部 '+records.length+' 项'
        toggle.setAttribute('aria-expanded',String(expanded))
      },'sd-expand')
      toggle.setAttribute('aria-expanded','false')
      dest.panel.append(toggle)
    }
    render(false)
  }
  const taskSources=makeTaskSources(sources,read)
  const tasks=collectTasks(taskSources)
  tasks.then(({items,failed})=>{
    if(!alive())return
    drawQueue(queue,brief,items,failed,inspect,refresh)
    const next=items[0]
    if(next){
      const shortcut=button('下一步 · '+heading(next.row,next.source.name),()=>{
        const target=queue.list.querySelector('button.sd-task')
        target?.focus()
        target?.click()
      },'sd-next')
      journey.panel.append(shortcut)
    }
  })
  fill(journey,'lifecycle/overview',data=>renderJourney(journey,data.lifecycle,inspect))
  fill(schools,'progress',data=>{
    const records=entries(data)
    const groups=new Map()
    for(const row of records){
      const key=row.target_school || row.id
      if(!groups.has(key))groups.set(key,{first:row,count:0,tone:groups.size%3})
      groups.get(key).count++
    }
    const preview=Array.from(groups.values()).slice(0,3).map(g=>g.first)
    showRows(schools,records,'暂无院校申请记录。',row=>{
      const group=groups.get(row.target_school || row.id)
      const b=button('',()=>inspect(b,'申请详情 · #'+row.id,{...row,handler_name:row.handler?.name,update_time:row.last_updated}),'sd-row')
      const crest=schoolMark(row.target_school,group.tone)
      const status=el('span',row.stage_label||'待核实','sd-status '+({
        document_prep:'rust',under_review:'gold',visa_processing:'gold'
      }[row.stage]||'mint'))
      const sub=[row.target_major||row.next_action||'专业待确认']
      if(group.count>1){
        sub.push('记录 #'+row.id)
        if(group.first===row)sub.push('同校 '+group.count+' 项')
      }
      b.append(crest,titlePair(row.target_school||'院校待确认',sub.join(' · ')),status,icon('right'))
      return b
    },preview)
  })
  fill(changes,'progress',data=>{
    const events=entries(data).flatMap(a=>(a.events||[]).filter(publicMessage).map(e=>({...e,target_school:a.target_school})))
    events.sort((a,b)=>String(b.create_time).localeCompare(String(a.create_time)))
    showRows(changes,events,'暂无新的申请动态。',row=>record(row,'申请动态',row.target_school))
  })
  fill(team,'workspace/team',data=>{
    const members=entries(data).filter(m=>m.status==='active').sort((a,b)=>Number(b.is_primary)-Number(a.is_primary))
    showRows(team,members,'暂无已分配的服务成员。',(m,i)=>{
      const b=button('',()=>inspect(b,'团队成员',m),'sd-row')
      const name=m.user_name||'服务成员'
      b.append(el('span',Array.from(name)[0],'sd-initial sd-tone'+i%3),titlePair(name,m.team_role_label||m.team_role),icon('right'))
      return b
    })
  })
  fill(dates,'academic/deadlines',data=>{
    const deadline=taskSources.find(s=>s.name==='截止日')
    const rows=entries(data).filter(r=>!['done','cancelled','missed'].includes(r.status)&&r.deadline)
    rows.sort((a,b)=>timeInfo(a.deadline).instant-timeInfo(b.deadline).instant)
    showRows(dates,rows,'暂无待处理的学业截止日。',row=>{
      const t=timeInfo(row.deadline)
      const b=button('',()=>inspect(b,'学业截止日',row,deadline.actions(row)),'sd-row')
      b.append(el('span',t.date||'待核对','sd-date'+(t.overdue?' sd-hot':'')),titlePair(row.title,t.label),icon('right'))
      return b
    })
  })
  function record(row,kind,sub) {
    const b=button('',()=>inspect(b,kind,row),'sd-row')
    b.append(titlePair(heading(row,kind),[sub,(row.create_time||row.created_at||'').slice(0,16)].filter(Boolean).join(' · ')),icon('right'))
    return b
  }
  const notices=homeNotices(read,publicMessage)
  notices.then(rows=>{
    if(!alive())return
    news.list.replaceChildren()
    showRows(news,rows,'暂无站内通知。',row=>record(row,'站内通知'))
  }).catch(err=>{
    if(!alive())return
    news.list.replaceChildren()
    errorNote(news.list,err,refresh)
  })
  updateCounts(ctx,tasks,notices,alive).then(()=>{
    // 上方待办和日期异步加载后，保持刚从铃铛选中的通知列表可见。
    if(alive() && document.activeElement===news.panel)news.panel.scrollIntoView({block:'center'})
  })
  const archive=card(root,'校务待办记录','sd-archive')
  fill(archive,'/api/junqin/todos',data=>{
    const all=entries(data).filter(publicMessage)
    if(!all.length){archive.panel.remove();return}
    showRows(archive,all,'',row=>record(row,'校务待办',row.status_label||row.status))
  })
}
