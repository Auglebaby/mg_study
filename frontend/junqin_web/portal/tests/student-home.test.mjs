import test from 'node:test'
import assert from 'node:assert/strict'
import { collectTasks, timeInfo, taskOrder, groupSummary, taskCountLabel, badgeText } from '../student-tasks.js'
import { chatPath, butlerRequest, transactionLookup } from '../butler.js'

test('铃铛合计完整待办和可见通知，空或未读完不报错误总数',()=>{
  assert.equal(badgeText(7,1),'8')
  assert.equal(badgeText(0,0),'')
  assert.equal(badgeText(null,1),'1+')
  assert.equal(badgeText(7,null),'7+')
  assert.equal(badgeText(5,1,true),'6+')
  assert.equal(badgeText(null,null),'!')
  assert.equal(badgeText(0,null),'!')
  assert.equal(badgeText(99,1,true),'99+')
  assert.equal(badgeText(0,1),'1')
  assert.equal(badgeText(99,0),'99')
  assert.equal(badgeText(60,40),'99+')
})

test('只读台账问法分派到查询，保留办理、多意图及他人资料的边界',()=>{
  for(const [subject,canonical] of [['请假','查询我的请假记录'],['反馈','查询我的工单记录'],
    ['投诉进度','查询我的工单记录'],['成绩','查询我的成绩'],['分数','查询我的成绩'],['绩点','查询我的成绩']]){
    for(const prefix of ['查看','查询','我想看看','帮我查一下']){
      const text=prefix+subject+'？'
      assert.equal(chatPath(text),'/api/junqin/portal/chat',text)
      assert.equal(transactionLookup(text),canonical,text)
    }
  }
  for(const text of ['我要请假','申请病假','确认','查室友的成绩','帮我查请假和成绩','查询工单 #8','我要投诉','我想请假一天']){
    assert.equal(transactionLookup(text),null,text)
  }
  for(const text of ['查看别人的成绩','查一下室友的请假记录','查看同学的投诉记录']) {
    assert.equal(chatPath(text),'/api/qimei/chat/messages',text)
  }
})

test('学生查询跨配置保持同一路径，受限记录不会传给通用聊天',()=>{
  for(const text of ['账单','我的合同','费用明细','申请状态','我的申请','我的报考','留学圈帖子','邀请记录',
    '我的记忆','我的目标','柏林时间','12+35','转接记录','求助进度','我的待办','站内通知','我的档案','我的服务团队']){
    for(const prefix of ['查看','帮我查一下','我想看看']){
      for(const model_session_only of [false,true]){
        assert.equal(chatPath(prefix+text,{config:{model_session_only}}),'/api/qimei/chat/messages',prefix+text)
      }
    }
  }
  for(const intent of ['progress_query','academic_query','fees_query','referral','support_status','business_support']){
    const state={rows:[{role:'user',content:'查看'},{role:'assistant',intent,reply:'记录'}]}
    assert.deepEqual(butlerRequest('聊聊电影','zh',state).client_history,[],intent)
  }
})

const now = Date.parse('2026-12-21T10:00:00+08:00')
const source = (name, rows) => ({ name, load: async () => rows, include: r => r.status !== 'done' })
test('逾期、今天、明天、紧急、后续与无日期按同一规则排序', async () => {
  const inputs = [{id:6}, {id:5,deadline:'2026-12-26'}, {id:4,priority:'urgent'},
    {id:3, due_at:'2026-12-22 15:00:00'}, {id:2, due_time:'2026-12-21'},
    {id:1, deadline:'2026-12-21T09:58:00'}, {id:7,status:'done'}]
  const {items}=await collectTasks([source('文书',inputs.slice(0,3)), source('截止日',{items:inputs.slice(3)})],now)
  assert.deepEqual(items.map(x=>x.row.id),[1,2,3,4,5,6])
  assert.equal(items[0].time.overdue,true)
  assert.equal(items[1].time.overdue,false)
  assert.equal(items.at(-1).time.label,'')
  assert.equal(groupSummary(items).attention,3)
})
test('同一来源同一单据去重，保留同名记录及跨来源相同编号',async()=>{
  const rows=[{id:2,title:'加申费'},{id:1,title:'加申费'},{id:2,title:'加申费'}]
  const {items}=await collectTasks([source('费用',rows),source('文书',rows.slice(0,1))],now)
  assert.equal(items.length,3)
  assert.equal(items.sort(taskOrder)[0].row.id,1)
})
test('拒绝把部分失败当成空数据',async()=>{
  const failedSource={name:'合同',load:async()=>{throw new Error('offline')}}
  const {items,failed}=await collectTasks([failedSource,source('任务',[{id:2}]),source('待办',{})],now)
  assert.deepEqual(failed,['合同','待办'])
  assert.equal(items.length,1)
  assert.deepEqual(await collectTasks([source('任务',[])],now),{items:[],failed:[]})
  assert.equal(taskCountLabel(items,failed),'已读取 1')
  assert.equal(taskCountLabel([],failed),'—')
  assert.equal(taskCountLabel([],[]),'0')
})
test('时间按北京时间计算，支持返回时区和无日期',()=>{
  assert.equal(timeInfo('2026-12-21T16:10:00Z',now).days,1)
  assert.equal(timeInfo('2026-12-21 12:15:00',now).days,0)
  assert.equal(timeInfo('2026-12-22',now).label,'明天截止')
  assert.equal(timeInfo('invalid',now).label,'')
})
test('顾问查询及追问走学生助手，保留办理和危机优先级，避免回放负责人原答',()=>{
  const q='/api/qimei/chat/messages'
  const state={rows:[{role:'user',content:'我的申请谁在跟进？'},{role:'assistant',intent:'consultant_query',reply:'陈老师'}]}
  for(const s of ['换了顾问，谁来跟进申请？','我的申请谁管','新老师接手了吗','顾问交接进度','我室友的顾问是谁','我现在的顾问是哪位'])assert.equal(chatPath(s),q,s)
  for(const s of ['现在呢？','那他确认了吗？','松林大学呢？','这所学校还是他负责吗？','怎么联系他？'])assert.equal(chatPath(s,state),q,s)
  assert.equal(chatPath('怎么背单词',state),'/api/junqin/portal/butler/chat')
  assert.equal(chatPath('投诉顾问',state),'/api/junqin/portal/chat')
  assert.equal(chatPath('我想自杀，请帮我联系顾问',state),q)
  assert.deepEqual(butlerRequest('换话题','zh',state).client_history,[])
})
test('档案回到同一助手确认，保留原办理入口，预览内容不进入通用对话',()=>{
  const q='/api/qimei/chat/messages'
  const state={rows:[{role:'user',content:'帮我更新档案，语言成绩雅思7分'},
    {role:'assistant',intent:'profile_info',reply:'预览',data:{preview:true}}]}
  assert.equal(chatPath(state.rows[0].content),q)
  for(const text of ['取消','确认档案 23','确认提交投诉 42'])assert.equal(chatPath(text,state),q)
  assert.deepEqual(butlerRequest('下个话题','zh',state).client_history,[])
  assert.equal(chatPath('我要投诉',state),'/api/junqin/portal/chat')
  assert.equal(chatPath('确认档案 23',{...state,pending:{}}),'/api/junqin/portal/chat')
})
