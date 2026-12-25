import test from 'node:test'
import assert from 'node:assert/strict'
import { navigationItems } from '../student-nav.js'

const modules = [['overview','总览'],['butler','AI 留学管家'],['applications','申请与文书'],
  ['academic','学业与考务'],['care','心理关怀'],['administration','行政服务']]
const extras = [['scores','我的成绩'],['progress','申请进度']]
const selected = rows => rows.filter(r=>r.active).map(r=>r.key)

test('桌面与服务菜单保持授权顺序，不重复展示 AI 管家，不修改输入',()=>{
  const original=structuredClone(modules)
  const {desktop,services,mobileKey}=navigationItems(modules,extras,'care')
  assert.deepEqual(desktop.map(x=>x.key),['overview','applications','academic','care','administration'])
  assert.equal(desktop[0].title,'首页')
  assert.deepEqual(services.map(x=>x.key),['applications','academic','care','administration','scores','progress'])
  assert.deepEqual(selected(desktop),['care'])
  assert.deepEqual(selected(services),['care'])
  assert.equal(mobileKey,'services')
  assert.deepEqual(modules,original)
})
test('无授权的行政服务、成绩不会自动出现在学生菜单',()=>{
  const {desktop,services}=navigationItems(modules.slice(0,-1),[],'care')
  for(const list of [desktop,services]) assert(!list.some(item=>['administration','scores'].includes(item.key)))
})
test('成绩、进度与行政子页分别保留主导航和服务菜单的选中状态',()=>{
  for(const [key,section,service] of [['scores','academic','scores'],['progress','applications','progress'],
    ['leave','administration','administration'],['feedback','administration','administration']]){
    const {desktop,services,mobileKey}=navigationItems(modules,extras,key)
    assert.deepEqual(selected(desktop),[section])
    assert.deepEqual(selected(services),[service])
    assert.equal(mobileKey,'services')
  }
  for(const key of ['overview','applications']) assert.equal(navigationItems(modules,extras,key).mobileKey,key)
})
