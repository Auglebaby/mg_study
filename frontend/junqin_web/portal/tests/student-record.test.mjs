import assert from 'node:assert/strict'
import {test} from 'node:test'
import {reminderText, dateParts, deadlineHint, recordView} from '../student-record.js'

test('提醒天数按实际安排合并，关闭、当天、缺失值可区分',()=>{
  for(const [enabled,days,text] of [
    [false,[1,3,7],'未开启提醒'],
    [true,[1,3,3,7],'提前7、3、1天'],
    [true,[7,0,3,0],'提前7、3天及当天'],
    [true,[0],'当天'],
    [true,[-1,0.5,'3',null],'已开启提醒']
  ]) assert.equal(reminderText(enabled,days),text)
})

test('日历保留业务时间，不按浏览器时区换算，无效值回退',()=>{
  assert.deepEqual(dateParts('2026-12-28 09:00:00'),{day:'28',month:'12月',date:'2026年12月28日',weekday:'星期一',clock:'09:00'})
  assert.equal(dateParts('2026-02-30 08:00:00'),null)
  assert.equal(dateParts('2026-02-16T01:30:00Z'),null)
  assert.equal(deadlineHint({days_left:0}),'今天')
  assert.equal(deadlineHint({days_left:-1,status:'done'}),'已完成')
  assert.equal(deadlineHint({days_left:0,is_overdue:true}),'已逾期')
})

test('展示模型不修改原行，摘要只选择允许的字段，保留零分及其他资料',()=>{
  const row=Object.freeze({title:'内部信息',course_name:'数学',score:0,credit:3,student_name:'测试',status:'done'})
  const view=recordView(row,'课程成绩',{course_name:'课程',status:'状态'},String)
  assert.equal(view.title,'数学')
  assert.equal(view.metric.value,'0 分')
  assert.equal(view.fields.credit,3)
  assert.equal(view.meta.student_name,'测试')
  assert.equal(row.score,0)
})

test('公开进度按时间展示，保留历史进度及原始备注',()=>{
  const row={interest_type:'硕士',intended_country:'德国',progress_label:'准备中',progress_time:'10:00',
    progress_history:[{progress_label:'已登记',progress_time:'09:00'}],note:'测试'}
  const view=recordView(row,'我的意向',{interest_type:'方向'},String)
  assert.equal(view.title,'德国 · 硕士')
  assert.deepEqual(view.highlights.map(h=>h.text),['准备中','10:00','已登记'])
  assert.equal(view.fields.note,'测试')
})

test('申请当前进展、下一步与可展开记录分开，未授权的附加字段不变成可见分组',()=>{
  const row={target_school:'学校',progress_detail:'已提交',next_action:'等结果',
    events:[{title:'提交记录'}],unknown:[{title:'不应显示'}]}
  const view=recordView(row,'申请院校',{target_school:'学校',events:'进展记录'},String)
  assert.deepEqual(view.groups,[{label:'进展记录',items:row.events}])
  assert.deepEqual(view.highlights.map(h=>h.text),['已提交','等结果'])
})

test('金额与币种保持一致，缺少时间时不推断日期',()=>{
  const charge=recordView({amount:1000,currency:'CNY'},'费用明细',{},String)
  assert.equal(charge.metric.value,'¥ 1,000')
  const unknown=recordView({deadline_type:'exam',deadline:'时间待定'},'学业截止日',{},String)
  assert.equal(unknown.calendar,null)
  assert.equal(unknown.fields.deadline,'时间待定')
})
