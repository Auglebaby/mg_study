import assert from 'node:assert/strict'
import { beforeEach, test } from 'node:test'
import { clearChat, clearSession, customerTurn, readChat, saveChat, setSession } from '../storage.js'

function memoryStorage() {
  const items = new Map()
  return {
    getItem: key => items.get(key) ?? null,
    setItem: (key, value) => items.set(key, String(value)),
    removeItem: key => items.delete(key)
  }
}

beforeEach(() => {
  for (const key of ['sessionStorage', 'localStorage']) {
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value: memoryStorage() })
  }
})

const history = Array.from({ length: 11 }, (_, i) => ({
  query: i + ' 联系 18800007019', answer: '<think>内部</think>a@example.org'
}))

test('客服仅保存最近十轮脱敏问答，清除一个角色不影响另一个', () => {
  for (const role of ['visitor', 'prospect']) {
    saveChat(role, { history, conversation_id: 'ignored' })
    const stored = JSON.parse(localStorage.getItem('portal:chat:' + role))
    assert.deepEqual(Object.keys(stored).sort(), ['history', 'updatedAt'])
    assert.equal(stored.history.length, 10)
    assert.deepEqual(stored.history[0], { query: '1 联系 188****7019', answer: '***@***' })
    assert.deepEqual(readChat(role).history, stored.history)
  }
  clearChat('visitor')
  assert.equal(localStorage.getItem('portal:chat:visitor'), null)
  assert.equal(readChat('prospect').history.length, 10)
  globalThis.sessionStorage = memoryStorage()
  assert.deepEqual(readChat('prospect').history, [])
})

test('满 24 小时、JSON 损坏或结构异常时清除记录', t => {
  const key = 'portal:chat:visitor'
  const updatedAt = Date.now()
  let now = updatedAt + 24 * 60 * 60 * 1000 - 1
  t.mock.method(Date, 'now', () => now)
  localStorage.setItem(key, JSON.stringify({ updatedAt, history }))
  assert.equal(readChat('visitor').history.length, 10)
  now++
  for (const value of [localStorage.getItem(key), '{', JSON.stringify({ updatedAt: now, history: [null] })]) {
    localStorage.setItem(key, value)
    assert.deepEqual(readChat('visitor').history, [])
    assert.equal(localStorage.getItem(key), null)
  }
})

test('学生只在当前标签保留会话 ID，退出清理凭证、新旧历史', () => {
  setSession('test-session')
  saveChat('student', { history, conversation_id: 'student-id' })
  assert.equal(localStorage.getItem('portal:chat:student'), null)
  assert.deepEqual(readChat('student'), { history: [], conversation_id: 'student-id' })
  for (const role of ['visitor', 'prospect']) {
    saveChat(role, { history })
    sessionStorage.setItem('portal:' + role, 'legacy')
  }
  clearSession()
  for (const role of ['visitor', 'prospect', 'student', 'session']) {
    assert.equal(sessionStorage.getItem('portal:' + role), null)
    assert.equal(localStorage.getItem('portal:chat:' + role), null)
  }
})


test('报名原句和单独发送的姓名不进入本机历史或后续客服上下文', () => {
  const turns = [
    customerTurn('选1，我叫测试访客，手机号13800001234', '联系方式：138****1234', true),
    customerTurn('测试访客', '请提供手机号或邮箱', true),
    customerTurn('学费多少', '请说明项目', false)
  ]
  for (const role of ['visitor', 'prospect']) {
    saveChat(role, { history: turns })
    assert.doesNotMatch(localStorage.getItem('portal:chat:' + role), /测试访客|13800001234/)
    assert.deepEqual(readChat(role).history.map(t => t.query), ['活动报名', '活动报名', '学费多少'])
  }
})

test('报名卡随访客记忆到期，换身份和新对话均清除', t => {
  let now = Date.now()
  t.mock.method(Date, 'now', () => now)
  const pending_action = { stage: 'collecting', action_type: 'event_register', payload: { revision: 'example' } }
  for (const role of ['visitor', 'prospect']) {
    saveChat(role, { history, pending_action })
    assert.deepEqual(readChat(role).pending_action, pending_action)
    now += 86400000
    assert.equal(readChat(role).pending_action, undefined)
    for (const clear of [clearChat, clearSession]) {
      saveChat(role, { history, pending_action })
      clear(role)
      assert.equal(readChat(role).pending_action, undefined)
    }
  }
})
