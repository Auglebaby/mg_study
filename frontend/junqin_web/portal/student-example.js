// 仅供门户演示身份浏览。所有内容虚构，不读取业务库，不向真实接口转发示例 ID。
import { stages } from './hub-ui.js'

export function canPreview(isDemo, role, userId, demoUserId) {
  return isDemo === true && role === 'student' && Number.isSafeInteger(userId) && userId > 0 && userId === demoUserId
}

export function showingExample(profile,topic,ignoreMode=false) {
  const id=sessionStorage.getItem('portal:example:user')
  return canPreview(id!==null,profile.role_code,profile.user_id,Number(id)) &&
    (ignoreMode || (!topic && sessionStorage.getItem('portal:example:live')!=='1'))
}

export function filterPosts(posts, params) {
  const keyword=(params.get('keyword')||'').trim().toLowerCase()
  const filtered=posts.filter(p=>p.status!=='deleted' && (p.visibility==='public' || (p.visibility==='private' && p.is_mine))
    && (params.get('mine')!=='true' || p.is_mine)
    && ['country','category'].every(k=>!params.get(k)||params.get(k)===p[k])
    && [p.title,p.content].some(s=>s.toLowerCase().includes(keyword)))
  const from=Math.max(0,Number(params.get('offset'))||0)
  const limit=Math.max(1,Number(params.get('limit'))||12)
  return {items:filtered.slice(from,from+limit),total:filtered.length,public_ready:false}
}

export function exampleReader(now=Date.now()) {
  const day=n=>new Date(now+28800000+n*86400000).toISOString().slice(0,10)
  const stamp=(n,h=18)=>day(n)+' '+String(h).padStart(2,'0')+':00:00'
  const schools=[
    ['曼彻斯特大学','金融学硕士','待补件','document_prep','李老师','补充英文成绩单，核对学校盖章。'],
    ['爱丁堡大学','金融与投资硕士','审核中','under_review','周老师','核对个人陈述中的实习时间。'],
    ['格拉斯哥大学','国际金融硕士','已提交','submitted','李老师','申请已提交，留意推荐信邀请邮件。']
  ].map(([target_school,target_major,stage_label,stage,handler_name,next_action],i)=>({
    id:i+1,target_school,target_major,stage,stage_label,handler_name,handler:{name:handler_name},next_action,
    last_updated:stamp(-i,9),events:[{title:target_school+' · '+stage_label,content:next_action,create_time:stamp(-i,9)}]
  }))
  const doc={id:1,title:'确认个人陈述初稿',target_school:schools[1].target_school,version_no:1,is_current:true,
    status:'pending_student',status_label:'待确认',deadline:stamp(1),content:'请核对金融分析实习的时间、专业名称和项目经历，确认后由林老师精修。'}
  const tasks=['上传英文成绩单','核对推荐信邀请'].map((title,i)=>({
    title,id:i+1,task_type:i?'recommendation':'material',status:'todo',status_label:'待处理',application_id:i?3:1,
    target_school:schools[i?2:0].target_school,description:i?'请确认推荐人已收到邀请邮件。':'需覆盖全部学期并包含学校盖章。',due_at:i?stamp(5):stamp(3,17)
  }))
  const deadlines=['个人陈述初稿确认','英文成绩单补交','推荐信邀请核对','学术英语模拟考'].map((title,i)=>({
    id:i+1,title,deadline:[stamp(1),stamp(3,17),stamp(5),stamp(15,9)][i],
    deadline_type_label:schools[[1,0,2][i]]?.target_school||'在线考试',status:'pending',status_label:'未到期',reminder_enabled:true,reminder_days:[1]
  }))
  const team=['李老师','周老师','林老师'].map((user_name,i)=>({id:i+1,user_name,status:'active',is_primary:!i,
    team_role_label:['主顾问','申请顾问','文书导师'][i],description:['曼彻斯特大学、格拉斯哥大学','爱丁堡大学','个人陈述和推荐信'][i]}))
  const posts=[
    ['如何整理推荐信和补件材料？','我的做法是每所学校单独建文件夹，文件名写上日期，收到回执后放进同一个目录。','明宇','英国','other','我还会在表格里记下推荐人收到邀请的日期。'],
    ['第一次到曼城，行李多怎么去宿舍？','我会提前把宿舍英文地址和前台开放时间存到手机里，落地后先跟接机同学确认集合点。','小满','英国','transport','行李箱上也可以系一条容易认的行李带。'],
    ['开学第一周的生活清单','第一次住学生公寓，记得拍下入住时的房间状况，也可以和室友商量公共区域怎么轮流打扫。','林间','新加坡','daily_life','我们还列了一张共用物品清单。'],
    ['格拉斯哥的图书馆自习体验','上午靠窗的位置很安静。小组讨论时，我习惯提前在学校的预约系统里找讨论室。','朝夕','英国','daily_life','我也喜欢上午去。']
  ].map(([title,content,nickname,country,category,reply],i)=>({id:i+1,title,content,nickname,country,category,
    create_time:stamp(-i,9),visibility:'public',is_mine:!i,reply_count:1,replies:[{id:20+i,content:reply,nickname:'晴天',create_time:stamp(-i,11)}]}))
  const tips=[
    {title:'抵达前核对住宿信息',content:'把入住日期、宿舍地址和前台联系方式保存在手机中，留一份离线副本。',category_label:'住宿'},
    {title:'从机场前往校园',content:'查询学校迎新页的接机安排，核对集合地点和行李限制。',category_label:'交通'},
    {title:'了解校园健康服务',content:'在学校官网查找健康中心的联系方式和预约方式。',category_label:'健康'}
  ]
  const rows={
    progress:schools,'workspace/applications':schools,'workspace/team':team,'workspace/tasks':tasks,
    'progress/documents':[doc,{id:2,title:'学术简历',target_school:'曼彻斯特大学',version_no:2,status:'confirmed',status_label:'已确认',content:'教育背景、课程项目及实习经历已核对。'}],
    'workspace/materials':[{id:1,title:'本科在读证明',status_label:'已核对',content:'中英文版本'},{id:2,title:'英文成绩单',status_label:'待补交',content:'请补充学校盖章。'}],
    'workspace/email-auths':[{id:1,email_address_masked:'z***@example.org',authorization_scope:'院校申请邮件',authorization_status:'authorized'}],
    'workspace/email-digests':[{title:'格拉斯哥大学申请回执',summary:'院校已收到申请材料。',acknowledged:true}],
    'workspace/communications':[{title:'英国硕士申请进度沟通',content:'与李老师确认英文成绩单补交日期。',create_time:stamp(-1)}],
    'doc-ai/strategies':[{title:'金融与投资方向',description:'突出定量课程和实习经历。'}],
    'doc-ai/documents':[{id:3,title:'推荐信提纲',target_school:'格拉斯哥大学',version_no:1,status_label:'待导师复核',content:'课程项目、协作经历与研究能力。请由推荐人核实实际经历。'}],
    'doc-ai/authenticity':[{title:'本科在读证明',status_label:'已声明',description:'已核对原件与翻译件。'}],
    'lifecycle/deliverables':[{title:'第一轮选校方案',status_label:'已验收',description:'英国金融方向三所院校及申请时间表。'}],
    'doc-ai/competitiveness':[{title:'课程与实习经历',description:'补充量化分析项目。'}],
    'workspace/logs':[{title:'更新个人陈述初稿',create_time:stamp(-1)}],
    'lifecycle/predeparture':['核对护照有效期','保存录取通知','确认住宿地址','预约接机'].map((title,i)=>({id:i+1,title,status:i?'pending':'done',status_label:i?'待准备':'已完成'})),
    'academic/deadlines':deadlines,
    'academic/exam-applications':[{id:1,exam_name:'学术英语模拟考',exam_date:day(15),exam_location:'在线考试',status:'submitted',status_label:'已登记',country:'英国'}],
    'academic/custom-reminders':[{id:1,title:'检查推荐信回执',remind_at:stamp(4,9),status:'pending',status_label:'已开启',timezone:'Asia/Shanghai'}],
    'academic/service-records':[{title:'模拟考报名登记',content:'考前一天核对设备和考试链接。',create_time:stamp(-2)}],
    'fees/charges':[schools[0],schools[2]].map((s,i)=>({id:i+1,title:'加申学校费',target_school:s.target_school,
      amount:800,currency:'CNY',status:'acknowledged',status_label:'已核对',description:'申请院校增补服务'})),
    'fees/contracts':[{id:1,title:'英国硕士申请服务合同',status:'confirmed',status_label:'已确认',description:'选校、文书与院校申请服务'}],
    'fees/services':[{service_name:'院校申请跟进',status_label:'服务中'},{service_name:'个人陈述与简历精修',status_label:'服务中'}],
    'fees/satisfaction':[{survey_type:'文书服务',score:5,comment:'修改建议清楚，实习经历的时间也核对过了。',create_time:stamp(-3)}],
    'life/knowledge':tips,'life/countries':[{name:'英国'}],
    'lifecycle/resources':[{title:'新生报到资料',description:'按学校通知核对报到日期和地点。'}],
    'life/policies':[{title:'入学材料核对',content:'以学校当期录取通知及官方要求为准。'}],
    'life/interests':[{id:1,matched_policy_title:'英国硕士入学资料',country:'英国',status_label:'已了解'}],
    'upsell/leads':[{interest_type:'硕士阶段的研究规划',intended_country:'英国',note:'想了解申请博士前如何积累研究经验。',status_label:'已登记'}],
    'life/forum/private/conversations':[{student_id:2,nickname:'小满',title:'小满',last_content:'收到，谢谢你的材料清单！',unread_count:0}],
    '/api/junqin/notifications':[doc.title,'格拉斯哥大学申请已提交','李老师已接收陈老师移交的申请'].map((title,i)=>({title,create_time:stamp(-i,9),is_read:!!i})),
    '/api/junqin/todos':[]
  }
  const data={
    'workspace/profile':{detail:{id:1,target_country:'英国',target_major:'金融类硕士',academic_background:'经济学本科',confirmed_by_student:true},notice:'英国 · 金融类硕士申请'},
    'academic/scores':{scores:['金融市场学','统计学','学术英语'].map((course_name,i)=>({course_name,score:[89,92,87][i],semester:'秋季学期'}))},
    'academic/service-records':{records:rows['academic/service-records']},
    'lifecycle/overview':{lifecycle:{stages:Object.entries(stages).map(([code,label])=>({code,label})),current_stage:'application_prep',
      current_stage_label:'申请准备',stage_explanation:'正在准备申请材料，下一步是确认个人陈述初稿。'}},
    'life/emergency':{resource:{title:'紧急联系指南'},disclaimer:'演示资料不提供紧急号码，请查阅所在地官方求助信息。'},
    'psych/me/overview':{suggestions:['如果最近压力较大，可以向服务团队留言，预约一次沟通。'],recent_records:[]},
    'psych/care-preferences':{mode:'weekly',timezone:'Asia/Shanghai'},
    'upsell/consent':{consent:false},'upsell/recommendations':{items:[],copy:'当前未开启个性化推荐。'},
    'upsell/referral-program':{title:'同学邀请规则',description:'受邀同学确认后才建立关联。'},
    'life/forum/private/settings':{enabled:false},'life/forum/countries':{items:['英国','新加坡']},
    'life/forum/private/2/messages':{items:[{content:'收到，谢谢你的材料清单！',create_time:stamp(-1)}],peer:{can_send:false}}
  }
  return async (url,options={})=>{
    if((options.method||'GET')!=='GET'||options.body) throw {reason:'仅供浏览，请切换到真实业务后办理。'}
    const [path,query]=url.split('?')
    if(path==='life/forum/posts')return filterPosts(posts,new URLSearchParams(query))
    if(path.startsWith('life/forum/posts/'))return posts.find(p=>p.id===Number(path.split('/').at(-1)))
    if(path.startsWith('life/forum/private/contact/'))return {nickname:'社区同学',post_count:1,chat:{can_send:false,notice:'演示资料不支持发送私信。'}}
    if(path.startsWith('workspace/applications/'))return {application:schools.find(s=>s.id===Number(path.split('/').at(-1)))}
    if(path==='life/knowledge' && query)return tips
    if(Object.hasOwn(data,path))return data[path]
    return {items:Object.hasOwn(rows,path)?rows[path]:[]}
  }
}

// 演示业务只读同一份页面数据。追问只继承上一条示例回复明确选中的学校。
export async function exampleAnswer(text, read, last) {
  const answer = (body, school) => ({reply:'演示资料 · '+body, exampleSchool:school?.target_school})
  if (/提醒我|闹钟|考试提醒|确认设置|确认取消|提前.{1,8}(?:小时|分钟)/.test(text))
    return answer('演示模式仅供查询，未设置提醒。请切换到真实业务后重新发送提醒。')
  if (/请假|销假|投诉|工单|反馈|退[费款钱]|提交申请|转人工|联系顾问|设置提醒|帮我.{0,6}(提交|上传|修改|支付|联系|办理|发帖)|档案|授权/.test(text))
    return answer('这里只能查看示例。如需办理，请切换到真实业务后操作。')
  if (/截止|ddl|几号考|考试时间|什么时候考|考务|日程/i.test(text)) {
    const {items}=await read('academic/deadlines')
    const rows=/考试|几号考|什么时候考/.test(text)?items.filter(d=>d.deadline_type_label==='在线考试'):items
    return answer(rows.map(d=>d.deadline.slice(0,16)+'  '+d.title).join('\n'))
  }
  if (/^(?:我|我的|查查|查询|看看|查一下|请问|那)*(?:费用|账单|收费)|我的.{0,6}(费用|账单|收费)|加申学校费/.test(text)) {
    const {items}=await read('fees/charges')
    return answer(items.map(d=>d.target_school+' '+d.title+' '+d.amount+' '+d.currency+'（'+d.status_label+'）').join('\n'))
  }
  if (/成绩(?!单)|分数|绩点/.test(text)) {
    const {scores}=await read('academic/scores')
    return answer(scores.map(d=>d.course_name+' '+d.score+' 分').join('，')+'。未提供绩点。')
  }
  if (/文书|个人陈述|简历/.test(text)) {
    const {items}=await read('progress/documents')
    return answer(items.map(d=>d.target_school+' '+d.title+'（'+d.status_label+'）').join('\n'))
  }
  const {items}=await read('progress')
  const named=items.filter(s=>text.includes(s.target_school.replace(/大学$/,'')))
  if (!named.length && /大学|学院/.test(text) && /进度|谁|跟进|负责|补件|交接/.test(text))
    return answer('请确认学校名称。演示申请包括'+items.map(s=>s.target_school).join('、')+'。')
  const follow=/谁|跟进|负责|接手|顾问|交接|换了?老师|要补|补什么|补件|下一步|然后呢|怎么办/
  const inherited=follow.test(text) && !/大学|院校|所有|全部|各校/.test(text)
    ? items.find(s=>s.target_school===last?.exampleSchool) : null
  if (/签证进度|我的签证/.test(text)) return answer('示例没有签证记录，请切换到真实业务查询。')
  if(named.length || inherited || /申请进度|进度|网申|录取|offer|顾问|交接|跟进|谁负责|换了?老师|补件|成绩单|我的申请/i.test(text)) {
    if(inherited && /谁|跟进|负责/.test(text) && !/换|接手|交接/.test(text))
      return answer(inherited.target_school+'的申请由'+inherited.handler_name+'跟进。',inherited)
    if(inherited && /要补|补什么|补件|下一步|然后呢|怎么办/.test(text))
      return answer(inherited.target_school+'的下一步是'+inherited.next_action,inherited)
    const schools=named.length?named:inherited?[inherited]:items
    const handover=/换|交接|接手/.test(text)?'\n演示资料没有交接确认记录，无法确认是否已完成交接。':''
    return answer(schools.map(s=>s.target_school+'（'+s.stage_label+'），由'+s.handler_name+'跟进。'+s.next_action).join('\n')+handover,
      schools.length===1?schools[0]:null)
  }
  if (/签证|我的提醒|我的帖子|我的私信|我的合同|我发的帖/.test(text))
    return answer('这里没有对应的记录，请切换到真实业务查询。')
  return null
}
