import assert from 'node:assert/strict'
import {test} from 'node:test'
import {canPreview,exampleReader,filterPosts} from '../student-example.js'
import {groups} from '../student-pages.js'

test('显式演示登录、学生角色与同一有效账号缺一不可',()=>{
  assert.equal(canPreview(true,'student',7,7),true)
  for(const args of [[false,'student',7,7],[true,'guardian',7,7],[true,'student',8,7],
    [true,'student',7.5,7.5],[true,'student',0,0],[true,'student','7',7]]) assert.equal(canPreview(...args),false)
})
const build=(id,fields={})=>({id,title:'A',content:'B',visibility:'public',country:'英国',category:'other',...fields})
const posts=[build(1,{content:'材料'}),build(2,{visibility:'private',is_mine:true}),build(3,{status:'deleted',is_mine:true}),
  build(4,{visibility:'private'}),build(5,{country:'新加坡'}),build(6,{title:'材料清单',is_mine:true}),build(7,{status:'deleted'}),build(8,{is_mine:true})]
const find=query=>filterPosts(posts,new URLSearchParams(query))
const ids=result=>result.items.map(x=>x.id)
test('留学圈排除他人私密和删除内容，保留本人私密帖',()=>{
  assert.deepEqual(ids(find('')),[1,2,5,6,8])
})
test('关键词匹配标题或正文，叠加国家和分类筛选',()=>{
  assert.deepEqual(ids(find('keyword=材料&country=英国&category=other')),[1,6])
  assert.equal(find('country=新加坡&keyword=材料').total,0)
})
test('先按可见性和本人筛选再分页，总数跨页一致',()=>{
  const a=find('mine=true&limit=2'),b=find('mine=true&limit=2&offset=2')
  assert.deepEqual([a.total,b.total,ids(a),ids(b)],[3,3,[2,6],[8]])
})
test('示例只读，提交与删除在本地拒绝，不将记录编号提交到真实服务',async()=>{
  const read=exampleReader()
  for(const method of ['PATCH','POST','DELETE','PUT']) await assert.rejects(read('fees/charges/1/ack',{method}))
  await assert.rejects(read('workspace/materials',{body:{}}))
  assert.equal((await read('fees/charges')).items.length,2)
})
test('原型数据跨页面一致，日期按北京时间滚动，切换用户不复用变更',async()=>{
  const at=Date.parse('2026-12-20T16:00:00Z')
  const read=exampleReader(at)
  const schools=(await read('progress')).items
  assert.equal(schools.length,3)
  assert.deepEqual((await read('workspace/applications')).items,schools)
  assert.equal((await read('workspace/applications/2')).application.target_school,'爱丁堡大学')
  const dates=(await read('academic/deadlines')).items
  assert.equal(dates[0].deadline,'2026-12-22 18:00:00')
  assert.equal(dates[3].deadline,'2027-01-05 09:00:00')
  assert.equal((await read('workspace/tasks?mine=true')).items[0].due_at,dates[1].deadline)
  assert.deepEqual((await read('academic/scores')).scores.map(x=>x.score),[89,92,87])
  assert.equal((await read('fees/charges')).items.reduce((n,x)=>n+x.amount,0),1600)
  assert.equal((await read('lifecycle/predeparture')).items.length,4)
  assert.equal((await read('life/forum/posts?mine=true')).total,1)
  assert.equal((await read('life/forum/posts/1')).replies.length,1)
  schools.pop()
  assert.equal((await exampleReader(at)('progress')).items.length,3)
})
test('各业务栏目只有一个位置',()=>{
  for(const sections of Object.values(groups)) {
    const labels=sections.flatMap(([,left,right])=>[...left,...right])
    assert.equal(labels.length,new Set(labels).size)
  }
})
