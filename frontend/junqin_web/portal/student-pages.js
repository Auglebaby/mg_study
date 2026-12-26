import { el, button, link, display, heading } from './hub-ui.js'
import { icon, schoolMark } from './student-home.js'
import { timeInfo } from './student-tasks.js'

// 每组按左右栏排列。业务字段、可办理操作和权限仍由原 section 定义。
export const groups = {
  applications:[
    ['院校任务',['申请院校','任务'],['服务团队','个人档案']],
    ['材料与文书',['其他文书','材料','AI 文书'],['选校与文书策略','竞争力评估','真实性校验','阶段交付物']],
    ['邮件与沟通',['邮件摘要','沟通纪要'],['申请邮箱','操作日志']],
    ['录取与行前',['录取结果','录取改选申请'],['行前清单']]
  ],
  academic:[['考试与日程',['学业截止日','考务申请'],['课程成绩','自定义提醒','教务服务记录']]],
  fees:[['费用与授权',['费用明细','服务合同','服务项目'],['监护人授权','满意度评价']]],
  care:[['心理关怀',[],[]]],
  life:[
    ['海外生活',['行前清单','国家指南','海外资源'],['生活知识库','紧急联系']],
    ['升学与成长',['成长推荐','我的意向'],['增值服务授权']],
    ['政策与资源',['政策','视频'],['政策意向','邀请规则','同学邀请']]
  ],
  forum:[['留学圈',[],['私信','私信设置','已屏蔽同学']]]
}
const captions={
  applications:'查看院校进度，核对文书和待补材料。',
  academic:'查看考试、截止日和成绩。时间按北京时间显示。',
  fees:'逐笔核对费用，管理家长可查看的内容。',
  care:'给自己一点时间，听听今天的心情。',
  life:'准备行前清单，了解当地生活与校园支持。',
  forum:'和同学交流申请经验与海外生活。'
}
const marks={
  申请院校:'school',服务团队:'user',个人档案:'user',学业截止日:'calendar',课程成绩:'school',
  任务:'upload',费用明细:'coin',考务申请:'calendar',自定义提醒:'bell',私信:'mail',邮件摘要:'mail',
  国家指南:'school',生活知识库:'folder',行前清单:'tick',自助关怀:'sun',监护人授权:'user'
}
export function decorateRow(b,row,title,index) {
  b.className='sd-row sp-row'
  const [name,status]=b.children
  const sub=el('small')
  const label=el('span','','sd-info')
  const tone=index%3
  let mark=el('span','','sd-badge '+['mint','blue','gold'][tone])
  mark.append(icon(marks[title]||'doc'))
  const when=row.deadline || row.due_at || row.remind_at
  let secondary=row.target_school || row.description || row.summary || row.last_content || row.create_time
  if(title==='申请院校') {
    mark=schoolMark(row.target_school||row.school,tone)
    name.textContent=display(row.target_school||row.school||heading(row,'院校申请'))
    secondary=[row.target_major||row.major,row.handler_name||row.handler?.name].filter(Boolean).join(' · ')
    status.textContent=display(row.stage_label||row.status_label||row.stage||row.status||'查看')
  } else if(title==='我的意向' && row.progress_label) {
    secondary=[row.progress_label,row.progress_time].filter(Boolean).join(' · ')
    status.textContent='查看详情'
  } else if(title==='服务团队') {
    mark.className='sd-initial sd-tone'+tone
    mark.textContent=Array.from(display(row.user_name||'师'))[0]
    secondary=row.description
    status.textContent=display(row.team_role_label||row.team_role||'查看')
  } else if(title==='费用明细') {
    secondary=[secondary,row.status_label||display(row.status)].filter(Boolean).join(' · ')
    const money=row.amount??row.final_amount
    if(money!=null && Number.isFinite(Number(money))) {
      const unit=row.currency==='CNY'?'¥':row.currency||''
      status.textContent=unit+' '+Number(money).toLocaleString('zh-CN',{maximumFractionDigits:2})
    }
  } else if(title==='课程成绩') {
    secondary=row.semester||row.term
    if(row.score!=null)status.textContent=display(row.score)+' 分'
  } else if(title==='考务申请') {
    secondary=[row.exam_date,row.exam_location].filter(Boolean).join(' · ')
  } else if(title==='学业截止日' || title==='自定义提醒') {
    const date=timeInfo(when)
    if(date.date) {
      mark.className='sd-date'
      mark.textContent=date.date
      secondary=[date.hour?.trim()||'全天',row.deadline_type_label].filter(Boolean).join(' · ')
      status.textContent=display(row.status_label||row.status||'查看')
    }
  } else if(title==='任务' && when) secondary=[secondary,timeInfo(when).label].filter(Boolean).join(' · ')
  else if(title==='个人档案') secondary=[row.target_country,row.target_major].filter(Boolean).join(' · ')
  else if(title==='私信') {
    name.textContent=display(row.nickname||row.name||'社区同学')
    if(row.nickname||row.name) name.translate=false
    sub.translate=false
  }
  else if(title==='生活知识库') secondary=row.category_label
  else if(title==='自助关怀') secondary=row.suggestions?.[0]
  const hint=status.textContent
  if (row.user_name || row.guardian_name || row.student_name) name.translate=false
  if(secondary && secondary!==name.textContent && secondary!==hint && typeof secondary!=='object') sub.textContent=display(secondary)
  label.append(name)
  if(sub.textContent) label.append(sub)
  const attention=/补件|补交|待确认|待处理|逾期|未通过/.test(hint)
  status.className=hint==='查看'?'sp-view':'sd-status '+(attention?'rust':/审核|准备|待|未到期/.test(hint)?'gold':'mint')
  b.replaceChildren(mark,label,status,icon('right'))
}

export function pageLayout(root,ctx,tools) {
  const {page,label}=ctx
  const hero=el('div','','sd-hero sp-hero')
  const crumb=link('学生首页','#student/overview')
  crumb.append(icon('right'))
  const h=el('h1',label)
  h.tabIndex=-1
  hero.append(crumb,h,el('p',captions[page]))
  const ask=link(page==='care'?'和 AI 管家聊聊':'问问 AI 留学管家','#student/butler')
  ask.prepend(icon('sun'))
  ask.append(icon('arrow'))
  hero.append(ask)
  root.classList.add('sd-grid','sp-page','sp-'+page)
  const tabs=el('div','','sp-tabs')
  const sets=groups[page]
  const columns=[el('div','','sp-column'),el('div','','sp-column sp-side')]
  const blocks=new Map()
  const filters=[]
  let selected=ctx.group||0
  function show(index) {
    selected=index
    ctx.group=index
    filters.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)))
    for(const entry of blocks.values()) {
      entry.block.hidden=entry.group!==index
      if(!entry.block.hidden && !entry.loaded) {
        entry.loaded=true
        entry.load()
      }
    }
  }
  if(sets.length>1) {
    sets.forEach(([name],i)=>{
      const tab=button(name,()=>show(i),'sp-tab')
      tabs.append(tab)
      filters.push(tab)
    })
  }
  if(tools.childElementCount) tabs.append(tools)
  root.append(hero)
  if(tabs.childElementCount) root.append(tabs)
  root.append(...columns)
  show(selected)
  return {
    main:columns[0], side:columns[1],
    mount(block,title,load) {
      const set=sets.find(([,left,right])=>left.includes(title)||right.includes(title))
      const side=set?.[2].includes(title)?1:0
      block.classList.add('sd-card')
      const rank=(set||sets[0])[side+1].indexOf(title)
      block.dataset.rank=String(rank)
      const before=Array.from(columns[side].children).find(child=>Number(child.dataset.rank)>rank)
      columns[side].insertBefore(block,before||null)
      blocks.set(title,{block,load,group:Math.max(0,sets.indexOf(set)),loaded:false})
      show(selected)
    }
  }
}
