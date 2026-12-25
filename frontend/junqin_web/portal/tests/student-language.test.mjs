import { test } from 'node:test'
import assert from 'node:assert/strict'
import { locales } from '../voice.js'
import { groups } from '../student-pages.js'
import { languages, terms } from '../student-terms.js'
import { studentText } from '../student-language.js'

test('学生页词表和管家支持相同语言，每个分组、栏目都有本地翻译', () => {
  assert.deepEqual(['zh',...languages].sort(),Object.keys(locales).sort())
  for (const [key, values] of Object.entries(terms)) {
    assert.equal(values.length,languages.length,key)
    assert.ok(values.every(value=>typeof value==='string' && value.trim()),key)
    assert.equal(studentText(key,'zh'),key)
  }
  const tabs = ['首页','申请与文书','学业与考务','费用与授权','生活与成长','留学圈']
  for (const title of [...tabs,...Object.values(groups).flat(Infinity)]) {
    assert.ok(Object.hasOwn(terms,title),title)
    assert.doesNotMatch(studentText(title,'en'),/[一-龥]/,title)
  }
})

test('日期、截止时间、动态数量和失败提示保留业务含义', () => {
  const en = s=>studentText(s,'en')
  assert.equal(en('晚上好，申请与文书'),'Good evening, 申请与文书')
  assert.equal(en('2026年12月21日星期一'),'Monday, December 21, 2026')
  assert.equal(en('明天 18:00 截止'),'Due Tomorrow 18:00')
  assert.equal(en('查看回复（12）'),'View replies (12)')
  assert.equal(en('展开全部 16 项'),'Show all (16)')
  assert.equal(en('申请进度暂时无法读取，请稍后重试。'),'Application progress — Unable to load. Please try again later.')
  assert.equal(en('已逾期 · 今天 08:30'),'Overdue · Today 08:30')
  assert.equal(en('正在读取…'),'Loading…')
  assert.doesNotMatch(en('暂无记录'),/[一-龥]/)
})

test('未知内容、非法语言和不匹配的模板保留原文', () => {
  assert.equal(studentText('首页','xx'),'首页')
  for (const code of languages) {
    for (const value of ['张同学','2026-01-01 09:00','我想申请金融专业','toString','__proto__','AES-01793','<i>资料</i>']) {
      assert.equal(studentText(value,code),value)
    }
  }
})

