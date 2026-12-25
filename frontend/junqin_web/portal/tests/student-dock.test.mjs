import test from 'node:test'
import assert from 'node:assert/strict'
import { clampDock } from '../companion.js'
import { chatPath, butlerRequest } from '../butler.js'

test('拖动边界、极小视口和底部导航',()=>{
  assert.deepEqual(clampDock(400,760,390,844,56,34),{left:324,top:744})
  assert.deepEqual(clampDock(-50,-30,375,667,56),{left:10,top:10})
  assert.deepEqual(clampDock(9999,9999,40,40,56,20),{left:10,top:10})
  assert.deepEqual(clampDock(120,200,390,844,56,34),{left:120,top:200})
  assert.deepEqual(clampDock(500,900,390,844,54,66),{left:326,top:714})
})

test('退费和转人工走学生业务接口，旧演示记录不进入真实对话',()=>{
  const legacy={reader:()=>{throw new Error('不可调用示例数据')},rows:[
    {role:'user',content:'我的进度'},{role:'assistant',example:true,reply:'示例回复'}
  ]}
  for(const query of ['我要退费','转人工','我的申请进度']) {
    assert.equal(chatPath(query,legacy),'/api/qimei/chat/messages')
  }
  assert.deepEqual(butlerRequest('我要退费','zh',legacy).client_history,[])
})

test('回忆交给学生自己的会话，记忆问答不进入通用聊天历史',()=>{
  const legacy={config:{model_session_only:false},rows:[]}
  for(const text of ['我刚说了什么','复述一下我上条消息','你还记得我喜欢什么吗','记住我喜欢简短回答','我们刚才聊过什么']) {
    assert.equal(chatPath(text,legacy),'/api/qimei/chat/messages',text)
  }
  for(const intent of ['memory_save','memory_recall','memory_disabled']) {
    legacy.rows.push({role:'user',content:'记住我喜欢简短回答'},{role:'assistant',intent,reply:'简短回答'})
  }
  assert.deepEqual(butlerRequest('聊聊电影','zh',legacy).client_history,[])
  assert.equal(chatPath('我刚说了什么',{pending:{}}),'/api/junqin/portal/chat')
})

test('公开学习问法和安全求助交由学生助手处理',()=>{
  assert.equal(chatPath('如何背单词？'),'/api/qimei/chat/messages')
  assert.equal(chatPath('救命，我想请假'),'/api/qimei/chat/messages')
  const session={config:{model_session_only:true}}
  assert.equal(chatPath('给我一个十分钟的版本',session),'/api/qimei/chat/messages')
  assert.equal(chatPath('我要请假一天',session),'/api/junqin/portal/chat')
})

test('问候不依赖通用聊天服务，保留业务请求和待确认操作的优先级',()=>{
  for(const text of ['你好','在吗？',' 您好！','嗨～','早上好','Hello!','谢谢你','我想聊聊天','再见']){
    assert.equal(chatPath(text,{config:{model_session_only:false}}),'/api/qimei/chat/messages',text)
  }
  assert.equal(chatPath('你好，我要退费'),'/api/qimei/chat/messages')
  assert.equal(chatPath('你好，我想请假'),'/api/junqin/portal/chat')
  assert.equal(chatPath('你好',{pending:{}}),'/api/junqin/portal/chat')
  assert.equal(chatPath('你好，我想了解学校的排名'),'/api/junqin/portal/butler/chat')
})
