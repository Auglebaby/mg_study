import test from 'node:test'
import assert from 'node:assert/strict'
import { calendarDays, moveMonth } from '../student-care.js'
import { studentPage } from '../student.js'
import { api } from '../api.js'

test('周一为首列，月末补空，闰日、周日开头和跨年',()=>{
  const feb=calendarDays('2024-02')
  assert.deepEqual(feb.slice(0,4),[null,null,null,'2024-02-01'])
  assert.deepEqual(feb.slice(31),['2024-02-29',null,null,null])
  assert.equal(calendarDays('2024-01')[0],'2024-01-01')
  const dec=calendarDays('2024-12')
  assert.equal(dec.length,42)
  assert.equal(dec[6],'2024-12-01')
  assert.equal(dec[36],'2024-12-31')
  assert.equal(moveMonth('2024-12',1),'2025-01')
  assert.equal(moveMonth('2025-01',-1),'2024-12')
  assert.equal(calendarDays('2000-02').filter(Boolean).length,29)
  assert.equal(calendarDays('2025-02').filter(Boolean).length,28)
})
test('拒绝不合法月份',()=>{
  for(const v of ['2024-13','2024-00','1999-12','2100-01','2024-1','',null,202401])
    assert.throws(()=>calendarDays(v),RangeError)
})
test('新页面与旧直达地址按授权开放',()=>{
  for(const key of ['care','administration','leave','feedback']) {
    assert.equal(studentPage('#student/'+key)[0],key)
    assert.equal(studentPage('#student/'+key,[['overview']],[])[0],'overview')
  }
})
test('日历只开放本人 GET 与 PUT，员工和批量写入接口不可用',async t=>{
  globalThis.location={origin:'https://example.test'}
  t.after(()=>{ delete globalThis.location })
  const fetch=t.mock.method(globalThis,'fetch',async()=>Response.json({code:0,data:{}}))
  const path='/api/qimei/psych/me/moods'
  await api(path+'?month=2024-03')
  await api(path,{method:'PUT',body:{date:'2024-03-01',mood:'happy'}})
  for(const method of ['DELETE','POST','PATCH']) await assert.rejects(api(path,{method}))
  await assert.rejects(api(path+'/1'))
  await assert.rejects(api('/api/qimei/psych/students/1/overview'))
  assert.equal(fetch.mock.callCount(),2)
})
