import { display } from './butler-content.js'

// 只拆明确、独立的本人查分指令。不要把“提醒我明天查成绩”变成立即查分。
const score = /(?:请|帮我|麻烦|先|再|也|顺便|同时|给我)*(?:查询|查一下|查下|查查|查|看看|看一下|查看)(?:一下)?(?:我的|本人|我|本学期的?)?(?:考试)?(?:成绩(?!单|要求)|分数|绩点)/
const join = /(?:[\s，。；,;！？?!]|然后|并且|并|顺便|同时|以及|和|还要|再|也|另外|接着|帮我|请)+/
const first = new RegExp('^(' + score.source + ')(?:' + join.source + ')?(.+)$','s')
const last = new RegExp('^(.+?)' + join.source + '(' + score.source + ')$','s')
const reminder = /提醒我|提醒一下|设置提醒|设个提醒|定个提醒|安排提醒|加个提醒|闹钟|(?:设|定|加|安排).{1,45}提醒/

// 明确否定查分时，只把剩余的提醒交给提醒服务。
const declinedScore = new RegExp('(?:不用|不要|无需|别|不必)(?:再)?' + score.source)
export function reminderOnly(text) {
  if (!declinedScore.test(text) || /请假|工单|投诉|反馈|档案/.test(text)) return ''
  const rest = text.replace(declinedScore,'').replace(/^[\s，,。；;]*(?:只要|只需|只)?|[\s，,。；;]+$/g,'')
  return reminder.test(rest) && !/成绩|不要|不用|取消|删除|别提醒/.test(rest) ? rest : ''
}

export function splitScoreReminder(text) {
  const clean = text.trim().replace(/[，。；,;！？?!\s]+$/,'')
  if (!/提醒|闹钟/.test(clean) || /请假|投诉|反馈|工单|档案|取消|删除|别提醒|不(?:想|要|用|必|需要)|无需|他人|同学|室友/.test(clean)) return null
  const head = first.exec(clean)
  const tail = head ? null : last.exec(clean)
  const query = head?.[1] || tail?.[2]
  const task = head?.[2] || tail?.[1]
  if (!query || !task || !reminder.test(task) || /成绩|分数|绩点/.test(task)) return null
  return {score:query.replace(/^先/,''),reminder:task.replace(/^先/,'')}
}

export async function runScoreReminder(plan, query, preview) {
  function recover(error) {
    if (error.status === 401 || error.name === 'AbortError') throw error
  }
  let grades, result
  try {
    grades = display(await query(plan.score))
  } catch (error) { recover(error) }
  try {
    result = await preview(plan.reminder)
  } catch (error) { recover(error) }
  // 整条回复视为私有业务记录，不把成绩拼进外部模型上下文。
  return {
    role:'assistant', transaction:true, intent:result?.intent, data:result?.data,
    reply:'【成绩查询】\n' + (grades || '成绩查询失败，请稍后单独重试。') +
      '\n\n【提醒】\n' + (display(result?.reply) || '未收到提醒回执，请先查询“我的提醒”，再单独重试。')
  }
}
