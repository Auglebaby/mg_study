import test from 'node:test'
import assert from 'node:assert/strict'
import { chatPath, butlerRequest } from '../butler.js'
import { splitScoreReminder, runScoreReminder, reminderOnly } from '../combined-tasks.js'

const sample='查询我的成绩 提醒我明早9点考试'
const tasks=splitScoreReminder(sample)
test('成绩查询与提醒分开，顺序、空格、连接词不改变任务',()=>{
  assert.deepEqual(tasks,{score:'查询我的成绩',reminder:'提醒我明早9点考试'})
  for(const s of ['提醒我明早9点考试 查询我的成绩','查询我的成绩，顺便提醒我明早9点考试','先查询我的成绩然后提醒我明早9点考试','查询我的成绩提醒我明早9点考试'])
    assert.deepEqual(splitScoreReminder(s),tasks,s)
  assert.equal(splitScoreReminder('明早九点提醒我考试，再查一下成绩').reminder,'明早九点提醒我考试')
  assert.equal(splitScoreReminder('查成绩并设明早8点考试提醒').reminder,'设明早8点考试提醒')
  assert.equal(splitScoreReminder('设后天9点考试提醒再查成绩').reminder,'设后天9点考试提醒')
  assert.equal(chatPath('提醒我明早9点考试 查询我的成绩'),'/api/junqin/portal/chat')
  assert.equal(chatPath('提前30分钟'),'/api/qimei/chat/messages')
  assert.deepEqual(splitScoreReminder('查询我的成绩和提醒我明早9点考试'),tasks)
  assert.equal(reminderOnly('不用查成绩，只提醒我明早9点考试'),tasks.reminder)
  assert.equal(chatPath('不用查成绩，只提醒我明早9点考试'),'/api/qimei/chat/messages')
})
test('区分否定、提醒内容、风险、其他事务和提醒确认',()=>{
  for(const s of ['查成绩，不用设考试提醒','不用设提醒，只查成绩','查询我的成绩单','提醒我明早9点查成绩','查询成绩要求','查询我的成绩，明早请假并提醒我考试'])
    assert.equal(splitScoreReminder(s),null,s)
  assert.equal(chatPath('提醒我明早9点查成绩'),'/api/qimei/chat/messages')
  assert.equal(chatPath('确认设置',{rows:[{intent:'custom_reminder'}]}),'/api/qimei/chat/messages')
  assert.equal(chatPath('我不想活了，'+sample),'/api/qimei/chat/messages')
  assert.equal(chatPath(sample,{pending:{stage:'awaiting_confirm'}}),'/api/junqin/portal/chat')
})
test('分别调用一次、成绩不进入提醒或模型上下文，保留提醒会话',async()=>{
  const calls=[]
  const row=await runScoreReminder(tasks,async s=>{calls.push(s);return '合成课程 90 分'},async s=>{
    calls.push(s)
    return {reply:'请确认设置',intent:'custom_reminder',session_id:35,data:{preview:{title:'考试'}}}
  })
  assert.deepEqual(calls,[tasks.score,tasks.reminder])
  assert.match(row.reply,/90 分/)
  assert.match(row.reply,/确认设置/)
  assert.equal(row.intent,'custom_reminder')
  assert.equal(row.data.preview.title,'考试')
  assert.deepEqual(butlerRequest('换话题','zh',{rows:[{role:'user',content:sample},row]}).client_history,[])
})
test('失败隔离，不伪造成功，鉴权异常停止',async()=>{
  const fail=async()=>{throw new Error('not for display')}
  const grade=async()=>'分数 90'
  const reminder=async()=>({reply:'请确认设置',intent:'custom_reminder'})
  const a=await runScoreReminder(tasks,fail,reminder)
  assert.match(a.reply,/查询失败/)
  assert.match(a.reply,/请确认设置/)
  const b=await runScoreReminder(tasks,grade,fail)
  assert.match(b.reply,/分数 90/)
  assert.match(b.reply,/未收到提醒回执/)
  assert.doesNotMatch(b.reply,/not for display|已设置/)
  let called=false
  await assert.rejects(runScoreReminder(tasks,async()=>{throw {status:401}},async()=>{called=true}))
  assert.equal(called,false)
})
