import { confirmation } from './confirmation.js'
import { splitScoreReminder, runScoreReminder, reminderOnly } from './combined-tasks.js'
import { api } from './api.js'
import { createVoice, locales } from './voice.js'
import { labels } from './butler-labels.js'
import { onStudentLanguage, setStudentLanguage, studentLanguage, studentText } from './student-language.js'
import { display, element as el, renderCards, renderMarkdown, replyText } from './butler-content.js'

const paths = {
  menu: 'M3 5h18M3 12h13M3 19h18', close: 'M5 5l14 14M5 19 19 5',
  newChat: 'M12 4v16M4 12h16', search: 'M18 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  memories: 'M6 3h12v18l-6-4-6 4z', settings: 'M4 7h4m4 0h8M4 17h9m4 0h3M8 4h4v6H8zm5 10h4v6h-4z',
  mic: 'M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 11a7 7 0 1 0 14 0M12 18v4M9 22h6',
  send: 'M12 20V4m-7 7 7-7 7 7', latest: 'M12 4v16m-7-7 7 7 7-7',
  care: 'M12 20 4 12C-2 5 7 0 12 7 17 0 26 5 20 12Z',
  schedule: 'M3 5h18v16H3zm4-2v4m10-4v4M3 10h18m-13 5 3 3 5-5',
  life: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM2 12h20M12 2q-9 10 0 20 9-10 0-20',
  progress: 'M2 8l10-5 10 5-10 5zM6 10v7q6 5 12 0v-7m4-2v9',
  copy: 'M8 8h12v13H8zM4 16V3h11', like: 'M3 10h4v11H3zm4 1 5-9q4 0 2 7h5q3 0 2 4l-2 7H7'
}
function icon(key) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('aria-hidden', 'true')
  const path = document.createElementNS(svg.namespaceURI, key === 'book' ? 'use' : 'path')
  if (key === 'book') path.setAttribute('href', '#book')
  else path.setAttribute('d', paths[key === 'dislike' ? 'like' : key])
  if (key === 'dislike') path.setAttribute('transform', 'rotate(180 12 12)')
  svg.append(path)
  return svg
}

export function timeGroup(row, now = new Date()) {
  const stamp = row.update_time || row.updated_at || row.create_time
  const date = new Date(String(stamp).replace(' ', 'T'))
  // 比较本地日历日，避免夏令时影响昨天的判断。
  const day = d => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())
  const age = (day(now) - day(date)) / 86400000
  return age <= 0 ? 'today' : age === 1 ? 'yesterday' : age < 7 ? 'week' : 'earlier'
}

const defaults = ['查询我的申请进度', '帮我看看最近的学业节点', '最近压力很大，整夜睡不着']
const topics = [/压力|睡|心情/, /学业|截止|考试|提醒|成绩/, /医疗|海外|交通|租房/, /进度|材料/]
const topic = text => topics.findIndex(regex => regex.test(text))
export function questions(ui, popular = [], code = 'zh') {
  const items = [...new Set((ui?.suggestions || []).map(display).filter(Boolean))]
  const hot = popular.map(display).filter(Boolean)
  // 齐镁各语言模板的四个主题顺序相同，热门问题只有中文。
  const rank = text => {
    const id = code === 'zh' ? topic(text) : items.indexOf(text)
    const i = hot.findIndex(q => q === text || (id >= 0 && topic(q) === id))
    return i < 0 ? Infinity : i
  }
  const ordered = [...items].sort((a, b) => rank(a) - rank(b))
  const t = labels(code)
  const fallback = code === 'zh' ? [...hot, ...defaults] : [t.progress, t.academic, t.life]
  return [...new Set([...ordered, ...fallback])].slice(0, 3)
}

export function needsReplacement(draft, question) {
  return !!draft.trim() && draft !== question
}

const validId = n => Number.isSafeInteger(n) && n > 0
const busyVoice = state => ['requesting', 'listening', 'recognizing'].includes(state)

const transactions = '/api/junqin/portal/chat'
const specialized = '/api/qimei/chat/messages'
const naturalChat = '/api/junqin/portal/butler/chat'
const studentIntents = [
  /有哪些项目|有什么项目|项目列表|项目清单|项目目录|我的申请|申请状态|申请结果|申请院校|报考|服务团队|个人档案|我的档案|我的待办|今日待办|站内通知|我的任务|转接记录|求助状态|人工客服|我的记忆|长期记忆|我的偏好|我的目标|邀请记录|同学邀请|邀请码|邀请状态|账单|费用明细|我的费用|收费明细|缴费|服务合同|我的合同/,
  /(?:查|看|搜索|浏览|列出|显示).{0,14}(?:申请|待办|合同|费用|通知|顾问|邀请|转接|记忆|偏好|时间|时间表|档案|成绩|求助|项目|课程|政策|海外生活|语言班)/,
  /我(?:现在|平时|最近|一直)?(?:最|比较|很|更|不太|不再|不)?(?:喜欢|爱)/,
  /记住|记得|不要保存|别保存|(?:我|我们)(?:刚|上[一1]?[条句轮次个]|之前|以前).{0,12}(?:什么|啥|哪句|哪些|再说一遍)|(?:刚才|刚刚|上[一1]?[条句轮次])我.{0,10}(?:什么|啥|哪句)|(?:复述|重复|回顾|回忆).{0,6}我(?:刚|上)|我们聊过/,
  /顾问|跟进老师|申请老师|主顾问|新老师|交接|对接人|换了?老师|申请.{0,10}(?:谁|哪位|负责人|接手|跟进)|(?:谁|哪位|哪个老师).{0,12}(?:申请|对接我|跟进我)|(?:大学|学院).{0,10}(?:负责|跟进|谁)/,
  /学业|截止|ddl|考试|考务|准考证|论文|答辩|提醒/i,
  /申请进度|进度|网申|文书|offer|录取|签证|材料审核/i,
  /心情|压力|焦虑|难过|难受|郁闷|失眠|睡不着|孤独|想家|情绪|崩溃|想哭|抑郁|心累|很累|好累|自伤|自杀|不想活|轻生/,
  /就医|医院|医保|看病|租房|地铁|公交|交通|使馆|领事|紧急电话|报警|急救|海外生活|同学社区|社区/,
  /转介绍|老带新|优惠码|增值|续费|转人工|找老师|联系班主任|联系顾问/,
  /留学圈|帖子|发帖|发个帖|贴吧|退费|退款|退钱|退单|退课|退学费|退培训费|退报名费|不想学了|不学了/,
  /几点|几号|星期几|周几|现在时间|汇率|换算|计算器|摄氏度|华氏度|多少(?:公斤|千克|英里|公里|厘米|米|斤|磅)/
]

function asksForTool(content) {
  const compact = content.normalize('NFKC').replace(/\s+/g, '')
  const weather = /天气|气温|温度|下雨|降雨|冷不冷|热不热|带伞|雨伞|穿什么|刮风|下雪|降温|降水|晴天|几度|多云/
  if (weather.test(compact) && !/(?:随便聊|闲聊|天气(?:真好|很好|不错|真不错|好好))/.test(compact)) return true
  if (/^(?:再|然后|接着)(?:乘以?|除以|加上?|减去?)[+-]?\d+(?:\.\d+)?[。=!]?$/.test(compact)) return true
  const expr = compact.replace(/^(?:请问|请)?(?:我想|我要)?(?:帮我|给我)?(?:查一下|查看|查询|看看|查查|查|看)?(?:计算一下|计算|算一下|算一算|算算|算|求一下|求值)?[:，,]?/, '')
    .replace(/[?。!]+$/, '').replace(/(?:结果是多少|等于多少|是多少|得多少|等于几|是几|多少|等于|=)$/, '')
  if (/^\d{4}[-/]\d{1,2}[-/]\d{1,2}$/.test(expr)) return false
  return /^[\d零〇一二两三四五六七八九十百千.()+*/%×÷xX加上减去乘除以的-]+$/.test(expr)
    && /[\d零〇一二两三四五六七八九十百千)][+*/%×÷xX加减乘除的-]/.test(expr)
}

// 教务服务用“查询…记录”区分读取和填写，只有完整的本人查询短句可归一化。
export function transactionLookup(content) {
  const match=/^(?:请问|请|麻烦)?(?:我想|我要)?(?:帮我|给我)?(?:查看|查询|查一下|查下|查一查|查查|看看|看一下|看下|看|查)(?:一下)?(?:我的|本人)?(请假|反馈|工单|投诉|成绩|分数|绩点)(?:申请记录|记录|列表|情况|状态|进度|进展|结果)?[。！!？?呢吗]*$/.exec(content.trim())
  if(!match)return null
  if(match[1]==='请假')return '查询我的请假记录'
  if(['反馈','投诉','工单'].includes(match[1]))return '查询我的工单记录'
  return '查询我的成绩'
}

export function chatPath(content, state = {}) {
  const transaction = /请假|病假|事假|销假|紧急假|撤[销回].{0,6}假|请.{1,5}天假|工单|评价.{0,6}工单|补充.{0,6}工单|反馈|投诉|提交建议|成绩|查.{0,5}(?:分数|绩点)|我的绩点/
  if (requiresCare(content)) return specialized
  if (/(?:别人|同学|室友|舍友|朋友|他人).{0,6}(?:成绩|分数|绩点|请假记录|投诉记录|工单记录)/.test(content)) return specialized
  if (!state.pending && transactionLookup(content)) return transactions
  if (!state.pending && reminderOnly(content)) return specialized
  const last = state.rows?.at(-1)
  if (!state.pending && (/^(?:确认设置|确认取消|提前.{1,12}|改成提前.{1,12})[。！! ]*$/.test(content.trim())
    || (last?.intent === 'custom_reminder' && /^(?:确认|放弃|取消|算了|不用了|改成|明早|明天|后天|上午|下午|晚上|\d{1,2}[:：点])/.test(content))
    || (/^(?:请|帮我|麻烦|明早|明天|后天|上午|下午|晚上|\s|[0-9一二三四五六七八九十点分:：])*提醒我.{0,30}(?:查|看).{0,6}成绩/.test(content)
      && !splitScoreReminder(content)))) return specialized
  if (!state.pending && last?.data?.preview && /^(?:取消|放弃|确认(?:提交|更新)?(?:投诉|档案)\s*#?\d+)[。！! ]*$/.test(content.trim())) return specialized
  if (!state.pending && !/投诉|请假|工单|反馈/.test(content)
    && /(?:更新|补全|填写|完善|修改|录入)(?:我的|本人)?档案|(?:保存|记录)到档案|^确认(?:更新)?档案\s*#?\d+/.test(content)) return specialized
  if (state.pending || (content === '继续' && state.followups?.length) || transaction.test(content)) return transactions
  if (/活动|讲座|说明会|宣讲|分享会|公开课|开放日|沙龙|研讨会|交流会|招生会/.test(content)
    || (last?.intent === 'event_query' && /第.{1,2}[场个项条]|这场|那场|余位|名额|满了|还有位|还有票|在哪|哪里举办|地点|地址|几号|几点|什么时候|报名|报个名|参加|候补/.test(content))) return specialized
  if (/crm|升学咨询|咨询(?:意向|登记|进度|跟进|记录)|(?:硕士|博士|硕博|读研|留学)咨询|升学意向|我的意向|登记的咨询/i.test(content)
    || (last?.intent === 'inquiry_progress' && /上次|最近|最新|跟进|什么时候|有更新|有消息|联系我|详细|进展|再查|下一步|需要我做什么|有回复/.test(content))) return specialized
  if (last?.intent === 'consultant_query' && content.length <= 48 &&
      /谁|哪位|接手|接单|接收|收到|确认了|联系他|联系她|交接|负责|跟进|大学|学院|学校|现在呢|目前呢|等多久|换到|接了|再查一下/.test(content)) return specialized
  if (last?.intent === 'business_support' && last.data?.submitted === false
    && /^(?:是的?|确定|确认|对的?|需要|请联系顾问|确认转接|继续办理|不用了?|算了|不退了|只是问问|因为.{1,30})[啊呀吧！!。]*$/.test(content.trim())) return specialized
  // 学生助手能直接回应完整的短句。带业务内容的问候继续由原有规则判断。
  if (/^(?:你好+|您好|嗨+|哈[喽啰罗]|在吗|在不在|有人吗|早安|早上好|上午好|中午好|下午好|晚上好|晚安|hello|hi|hey|谢谢+你?|多谢|再见|拜拜|bye|thanks?|(?:我想|想|陪我|随便)?(?:聊聊|聊聊天|聊天))[呀啊哦呢哈吗吧啦]*[。，,！!？?~～]*$/i.test(content.trim())) return specialized
  return state.config?.model_session_only || publicStudyQuestion(content) || asksForTool(content)
    || studentIntents.some(intent => intent.test(content)) ? specialized : naturalChat
}

const requiresCare = text => /自杀|轻生|自残|自伤|伤害自己|不想活|想死|救命|紧急求助|生命危险|急救|报警|焦虑|崩溃|抑郁/.test(text)
// 与 qimei 的公开学习问法保持一致，业务数据和个人记忆不作为外发上下文。
export const publicStudyQuestion = text => /^(如何提高学习效率|如何背单词|如何做笔记|什么是光合作用|德国申请需要准备什么材料)[ 。！？?]*$/.test(text.trim())

function isCare(message) {
  return [message, message?.data].some(item => item && (
    /psych|emotion|care|handover|emergency|crisis|high.risk/i.test(item.intent) ||
    item.notice || item.risk?.triggered || item.high_risk || item.is_high_risk || item.risk?.high_risk ||
    /high|critical|urgent|severe|高/i.test(item.risk?.level || item.risk_level || item.risk)
  ))
}

export function shouldFallbackToButler(data) {
  if (data?.data?.tool || /^(agent_|forum_query|event_query|project_query|business_support)/.test(data?.intent || '')) return false
  return !isCare(data) && /没有可核实的当期资料|暂时没有可核实的答案|请提供一个明确城市/.test(data?.reply)
}

export function butlerRequest(content, language, state) {
  const client_history = []
  const rows = state.rows.slice(-12)
  for (let i = 1; i < rows.length; i++) {
    const [question, response] = [rows[i - 1], rows[i]]
    if (question.role !== 'user' || response.role !== 'assistant' || response.privateCare || isCare(response)
      || response.example || response.transaction || response.data?.preview || response.intent?.startsWith('memory_')
      || ['event_query', 'project_query', 'inquiry_progress', 'consultant_query', 'record_privacy', 'profile_info', 'feedback_submit',
          'progress_query', 'academic_query', 'fees_query', 'support_status', 'business_support',
          'portal_query', 'referral', 'exam_apply', 'custom_reminder'].includes(response.intent)) continue
    client_history.push({ query: display(question.content).slice(0, 800), answer: display(response.reply).slice(0, 800) })
  }
  return { query: content, language, conversation_id: state.butlerConversation || '', client_history }
}

export function renderButler({ root, token, signal, back, expire, conversation: state, pages, floating=false, openEventSignup }) {
  let config = state.config || { language: 'zh', options: [], ui: { welcome: '你好！想从哪里开始？', placeholder: '想聊点什么？' } }
  let t = labels(config.language)
  let popular = [], sessions = [], historyStatus = 'loading'
  let sending = false, reading = false, switching = false, away = false
  let turns = 0, requests = 0
  const request = (path, options = {}) => api('/api/qimei/chat/' + path, {
    token, signal: AbortSignal.any([signal, AbortSignal.timeout(path === 'messages' ? 60000 : 12000)]), ...options
  })

  const part = name => el('div', 'bt-' + name)
  const app = el('div', 'butler')
  const side = el('aside', 'bt-side')
  const shade = part('shade'), main = part('main'), top = part('top')
  const stream = part('stream'), feed = part('feed'), welcome = part('welcome')
  const composer = part('composer'), chips = part('chips'), box = part('box')
  const input = el('textarea'), search = el('input'), recent = part('recent')
  const status = part('alert'), languageError = part('alert'), replace = part('alert'), speech = part('speech')
  const dialog = el('dialog', 'bt-dialog')
  for (const region of [status, languageError, replace, speech]) region.setAttribute('role', 'status')
  feed.setAttribute('role', 'log')
  search.type = 'search'
  input.maxLength = 2000
  input.rows = floating ? 1 : 2
  input.value = state.draft
  function label(key, tag = 'span') {
    const item = el(tag, '', t[key])
    item.dataset.label = key
    return item
  }
  function control(key, click, glyph, compact = false) {
    const button = el('button')
    button.type = 'button'
    button.onclick = click
    if (glyph) button.append(icon(glyph))
    if (compact) {
      button.dataset.hint = key
      button.title = t[key]
      button.setAttribute('aria-label', t[key])
    } else button.append(label(key))
    return button
  }
  const menu = control('menu', () => toggleSide(side.hidden), 'menu', true)
  const create = control('newChat', () => openSession(), 'newChat')
  const searchBox = part('search')
  searchBox.append(icon('search'), search)
  search.oninput = listHistory
  side.append(create, searchBox, recent, control('memories', showMemories, 'memories'),
    control('settings', settings, 'settings'))
  const mobile = matchMedia('(max-width: 760px)')
  let keyboardFocus = false
  function toggleSide(open) {
    if (!open && side.hidden) return
    if (open && mobile.matches) voice.stop()
    side.hidden = !open
    main.inert = open && mobile.matches
    shade.hidden = !main.inert
    menu.setAttribute('aria-expanded', String(open))
    if (open) {
      create.focus()
      loadSessions()
    } else if (keyboardFocus) menu.focus({ preventScroll: true })
  }
  mobile.addEventListener('change', () => toggleSide(false), { signal })
  shade.onclick = () => toggleSide(false)
  app.onpointerdown = () => { keyboardFocus = false }
  app.onkeydown = event => {
    keyboardFocus = true
    if (event.key === 'Escape' && !dialog.open && !side.hidden) toggleSide(false)
  }
  side.hidden = shade.hidden = true
  menu.setAttribute('aria-expanded', 'false')
  const picker = el('select')
  const overview = el('a', '', '← 返回总览')
  overview.href = '#student/overview'
  if (floating) {
    const full=el('a','','全屏')
    full.href='#student/butler'
    const close=el('button','','关闭')
    close.type='button'
    close.setAttribute('aria-label','关闭管家对话')
    close.onclick=back
    top.append(icon('book'),label('brand','strong'),full,close)
  } else {
    top.append(menu)
    top.append(icon('book'), label('brand', 'strong'), overview, picker, control('home', back))
  }
  const latest = control('latest', bottom, 'latest')
  latest.className = 'bt-latest'
  latest.hidden = true
  stream.append(welcome, feed)
  const mic = control('mic', startVoice, 'mic', true)
  const submit = control('send', send, 'send', true)
  mic.className = 'bt-mic'
  submit.className = 'bt-send'
  box.append(input, speech, mic, submit)
  composer.append(latest, languageError, status, replace, chips, box, label('privacy', 'small'))
  main.append(top, stream, composer)
  app.append(side, shade, main, dialog)
  root.replaceChildren(app)
  const voice = createVoice({ language: config.language, signal, onChange: showSpeech })
  if(floating) root.addEventListener('close',()=>voice.cancel(),{signal})
  document.getElementById('companion')?.addEventListener('click', voice.stop, { signal })
  signal.addEventListener('abort', () => {
    state.draft = input.value
    if (dialog.open) dialog.close()
  }, { once: true })

  function updateInput() {
    input.style.height = 'auto'
    if (input.scrollHeight) input.style.height = input.scrollHeight + 'px'
    input.readOnly = sending || reading || busyVoice(voice.state)
    submit.disabled = input.readOnly || switching || !input.value.trim() || input.value.length > input.maxLength
    mic.disabled = input.readOnly || switching
    for (const button of app.querySelectorAll('.bt-chips button, .bt-links button, .chat-confirm button')) button.disabled = input.readOnly
    create.disabled = sending
    for (const button of recent.querySelectorAll('button')) button.disabled = sending
  }
  input.oninput = () => {
    status.replaceChildren()
    speech.replaceChildren()
    updateInput()
  }
  input.onkeydown = event => {
    if (!event.isComposing && event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      send()
    }
  }
  async function resetTransaction() {
    if (state.pending) {
      try {
        await api('/api/junqin/portal/chat', { token, signal, body: { query: '取消', pending_action: state.pending } })
      } catch (error) {
        if (error.status !== 409) throw error
      }
      feed.querySelector('.chat-confirm')?.remove()
    }
    state.pending = state.conversation = state.followups = null
  }

  function fill(question, quick = false) {
    if (input.readOnly) return
    const apply = async () => {
      if (quick && state.pending) {
        sending = true
        updateInput()
        try { await resetTransaction() }
        catch { status.replaceChildren(label('failed')); return }
        finally { sending = false; updateInput() }
      }
      replace.replaceChildren()
      input.value = question
      input.oninput()
      input.focus()
    }
    if (!needsReplacement(input.value, question)) return apply()
    replace.replaceChildren(label('draft'), control('replace', apply), control('keep', () => {
      replace.replaceChildren()
      input.focus()
    }))
  }

  function startVoice() {
    if (voice.state === 'unsupported' || state.informed) return voice.start(input.value)
    speech.replaceChildren(label('disclosure'), control('start', () => {
      state.informed = true
      voice.start(input.value)
    }), control('cancel', () => speech.replaceChildren()))
  }
  function showSpeech(next, text) {
    if (signal.aborted) return
    if (text !== undefined) input.value = text
    speech.replaceChildren()
    if (next !== 'idle') speech.append(label(next === 'unsupported' && !window.isSecureContext ? 'insecure' : next))
    if (busyVoice(next)) {
      replace.replaceChildren()
      status.replaceChildren()
      if (next !== 'requesting') {
        const wave = part('wave')
        wave.append(el('i'), el('i'), el('i'), el('i'), el('i'))
        speech.prepend(wave)
      }
      speech.append(control('stop', voice.stop), control('cancel', voice.cancel))
    }
    if (input.value.length > input.maxLength) speech.append(el('span', '', input.value.length + ' / 2000'))
    updateInput()
  }

  function drawChips() {
    const qs = floating && config.language==='zh' ? ['我的申请进度','最近的学业节点','如何做笔记']
      : questions(config.ui, popular, config.language)
    chips.replaceChildren(...qs.map((q, i) => {
      const btn = el('button')
      const index = config.language === 'zh' ? topic(q) : config.ui.suggestions?.indexOf(q)
      btn.title = q
      btn.append(icon(['care', 'schedule', 'life', 'progress'][index] || ['progress', 'schedule', 'life'][i]), el('span', '', q))
      btn.onclick = () => fill(q, true)
      btn.disabled = input.readOnly
      return btn
    }))
    chips.scrollLeft = 0
  }
  function populate(select) {
    const options = config.options.filter(o => Object.hasOwn(locales, o.code))
    select.replaceChildren(...options.map(o => new Option(o.native, o.code)))
    if (!options.length) select.add(new Option('中文', 'zh'))
    select.value = config.language
    select.setAttribute('aria-label', config.ui.language_label || '语言')
    select.onchange = () => changeLanguage(select.value, true)
    select.disabled = switching || !options.length
  }
  function translate() {
    app.lang = locales[config.language]
    const ui = text => studentText(text,config.language)
    overview.textContent = '← '+ui('返回总览')
    if (floating) {
      top.querySelector('a').textContent = ui('全屏')
      const close = top.querySelector('button')
      close.textContent = ui('关闭')
      close.setAttribute('aria-label',ui('关闭管家对话'))
      root.setAttribute('aria-label',ui('AI 留学管家'))
    }

    for (const item of app.querySelectorAll('[data-label]')) item.textContent = t[item.dataset.label]
    for (const item of app.querySelectorAll('[data-hint]')) {
      item.title = t[item.dataset.hint]
      item.setAttribute('aria-label', item.title)
    }
    populate(picker)
    search.placeholder = t.search
    search.setAttribute('aria-label', t.search)
    input.placeholder = floating && config.language==='zh' ? '输入问题，和管家聊聊…' : config.ui.placeholder
    mic.title = t.mic + ' · ' + t.disclosure
    input.setAttribute('aria-label', config.ui.placeholder)
    const text = config.ui.welcome.replace(/[,、]?\s*\{name\}(さん|님)?/, '')
    // 保留服务端问候和收尾问句，长自我介绍用五个场景概括。
    const title = text.replace(/^(.+?[!！])[^!！]+[。.]\s*([^。.]+[?？])$/, config.language === 'zh' ? '$1$2' : '$1 $2')
    const campus = el('img')
    campus.src = './campus.svg'
    campus.alt = ''
    welcome.replaceChildren(campus, el('h1', '', floating?ui('今天想聊点什么？'):title),
      floating?el('p','',ui('查申请、看日程，或聊聊你的留学生活。')):label('intro', 'p'))
    drawChips()
    listHistory()
    updateInput()
  }
  let pendingLanguage
  async function changeLanguage(code, fromPicker = false) {
    if (switching) { pendingLanguage = code; return }
    switching = true
    voice.setLanguage(config.language)
    speech.replaceChildren()
    replace.replaceChildren()
    languageError.replaceChildren()
    for (const select of app.querySelectorAll('select')) select.disabled = true
    updateInput()
    try {
      const next = await request('language' + (code ? '?language=' + code : ''))
      if (signal.aborted || pendingLanguage) return
      if (!Object.hasOwn(locales, next.language) || !Array.isArray(next.options) ||
          !next.ui?.welcome || !next.ui.placeholder || !Array.isArray(next.ui.suggestions)) throw new Error()
      state.config = config = next
      if (fromPicker) setStudentLanguage(config.language)
      t = labels(config.language)
      voice.setLanguage(config.language)
      speech.replaceChildren()
    } catch {
      languageError.replaceChildren(label('offline'), control('retry', () => changeLanguage(code, fromPicker)))
    } finally {
      switching = false
      if (!signal.aborted) {
        if (pendingLanguage) {
          const queued = pendingLanguage
          pendingLanguage = undefined
          return changeLanguage(queued)
        }
        translate()
        if (dialog.open && dialog.querySelector('select')) settings()
      }
    }
  }

  function bottom() {
    stream.scrollTop = stream.scrollHeight
    latest.hidden = true
    away = false
  }
  stream.onscroll = () => {
    away = stream.scrollHeight - stream.clientHeight - stream.scrollTop > 100
    latest.hidden = !away
  }
  function follow() {
    if (!away) bottom()
    else latest.hidden = false
  }

  function listHistory() {
    recent.replaceChildren()
    if (historyStatus) {
      recent.append(label(historyStatus))
      if (historyStatus === 'error') recent.append(control('retry', loadSessions))
      return
    }
    const query = search.value.trim().toLowerCase()
    for (const group of ['today', 'yesterday', 'week', 'earlier']) {
      const rows = sessions.filter(s => timeGroup(s) === group &&
        [s.title, s.summary].some(value => display(value).toLowerCase().includes(query)))
      if (!rows.length) continue
      recent.append(label(group, 'small'))
      for (const row of rows) {
        const button = el('button', '', display(row.title || row.summary) || t.newChat)
        button.onclick = () => openSession(row.id)
        button.disabled = sending
        if (row.id === state.id) button.setAttribute('aria-current', 'true')
        recent.append(button)
      }
    }
    if (!recent.childElementCount) recent.append(label('empty'))
  }
  async function loadSessions() {
    const seq = ++requests
    try {
      const data = await request('sessions')
      if (seq !== requests) return
      sessions = data.items.filter(s => validId(s.id))
      historyStatus = ''
    } catch {
      if (seq !== requests || signal.aborted) return
      historyStatus = 'error'
    }
    listHistory()
  }
  async function openSession(id) {
    if (sending) return
    const seq = ++turns
    voice.setLanguage(config.language)
    speech.replaceChildren()
    replace.replaceChildren()
    status.replaceChildren()
    if (mobile.matches) toggleSide(false)
    reading = true
    updateInput()
    try {
      await resetTransaction()
      let rows = []
      if (id) {
        status.append(label('loading'))
        const data = await request('sessions/' + id + '/messages')
        if (seq !== turns) return
        rows = data.messages.filter(m => ['assistant', 'user'].includes(m.role)).map((m, i, list) =>
          m.role === 'user' ? { role: m.role, content: display(m.content) } :
            { role: m.role, reply: display(m.content), message_id: m.id, intent: m.intent,
              question: display(list[i-1]?.content) })
      }
      state.butlerConversation = ''
      state.id = id
      state.rows = rows
      input.value = ''
      status.replaceChildren()
      drawRows()
      listHistory()
    } catch {
      if (seq === turns && !signal.aborted) status.replaceChildren(label('error'), control('retry', () => openSession(id)))
    } finally {
      if (seq === turns) {
        reading = false
        updateInput()
      }
    }
  }
  function drawRows() {
    feed.replaceChildren()
    welcome.hidden = !!state.rows.length
    for (const row of state.rows) appendRow(row)
    bottom()
  }
  function appendRow(row) {
    if (row.role === 'user') return feed.append(el('div', 'bt-user', row.content))
    const body = el('div', 'bt-answer')
    const byline = el('div', 'bt-byline')
    byline.append(icon('book'), label('brand', 'strong'))
    // 有些回复末尾带齐镁页面路径，改用下方受控动作。
    const text = replyText(row)
    body.append(byline)
    if (row.pending?.stage === 'awaiting_confirm') {
      const card = el('section', 'bt-card')
      card.append(el('strong', '', display(row.pending.summary)))
      const fields = el('dl', 'bt-preview')
      for (const [name, value] of Object.entries(row.pending.fields)) {
        fields.append(el('dt', '', display(name)), el('dd', '', display(value)))
      }
      card.append(fields, el('small', '', display(row.pending.confirm_hint)))
      body.append(card)
    } else body.append(renderMarkdown(text))
    if (!row.transaction) renderCards(body, row, { pages, label, control, fill, t: () => t, onEventSignup })
    if (row.pending && row.pending === state.pending) {
      const controls = confirmation(row.pending, text => {
        if (sending || input.readOnly) return
        input.value = text
        updateInput()
        send()
      })
      if (controls) body.lastChild.append(controls)
    }
    const actions = el('div', 'bt-tools')
    const copy = control('copy', async () => {
      try {
        if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text)
        else {
          const field = el('textarea')
          field.value = text
          body.append(field)
          field.select()
          try {
            if (!document.execCommand('copy')) throw new Error()
          } finally { field.remove() }
        }
        copy.replaceChildren(icon('copy'), label('copied'))
        copy.disabled = true
        setTimeout(() => {
          copy.replaceChildren(icon('copy'), label('copy'))
          copy.disabled = false
        }, 2000)
      } catch { status.replaceChildren(label('error')) }
    }, 'copy')
    actions.append(copy)
    if (validId(row.message_id)) {
      const ratings = [1, -1].map(rating => {
        const key = rating === 1 ? 'like' : 'dislike'
        const button = control(key, async () => {
          if (button.disabled || row.rating === rating) return
          ratings.forEach(b => { b.disabled = true })
          try {
            await request('feedback', { body: { message_id: row.message_id, rating } })
            row.rating = rating
            ratings.forEach(b => b.setAttribute('aria-pressed', String(b === button)))
          } catch {
            if (body.isConnected) status.replaceChildren(label('error'))
          } finally { ratings.forEach(b => { b.disabled = false }) }
        }, key)
        button.setAttribute('aria-pressed', String(row.rating === rating))
        return button
      })
      actions.append(...ratings)
    }
    body.append(actions)
    feed.append(body)
  }

  async function queryTransaction(query, requestSignal = signal) {
    const data = await api(transactions, { token, signal: requestSignal, body: {
      query: state.pending ? query : (transactionLookup(query) ?? query),
      conversation_id: state.conversation, pending_action: state.pending
    } })
    if (!data?.answer) throw new Error()
    feed.querySelector('.chat-confirm')?.remove()
    state.pending = data.pending_action
    state.conversation = data.conversation_id
    state.followups = data.followups
    return data.answer
  }

  // 旧消息上的按钮也必须按原编号重查，防止余位和开场状态变化。
  let booking = false
  async function onEventSignup(id) {
    if (!openEventSignup || booking || signal.aborted || !Number.isSafeInteger(id) || id <= 0) return
    const sessionId = state.id
    booking = true
    status.replaceChildren()
    try {
      const event = await api('/api/lvqing/events/' + id, {
        signal: AbortSignal.any([signal, AbortSignal.timeout(8000)])
      })
      if (signal.aborted || sessionId !== state.id || (floating && !root.open)) return
      if (event?.id !== id || !event.event_name) throw new Error()
      const time = value => Date.parse(value.replace(' ', 'T') + '+08:00')
      const now = Date.now()
      if (!(event.status === 'ongoing' || (event.status === 'upcoming' && time(event.start_time) >= now))
          || (event.end_time && !(time(event.end_time) > now))) {
        status.textContent = '该场已截止或已取消，请重新查看活动。'
        return
      }
      openEventSignup(event)
    } catch {
      if (!signal.aborted && sessionId === state.id) status.textContent = '暂时无法核对场次，请稍后重试。未提交报名。'
    } finally {
      booking = false
    }
  }

  async function studentMessage(content) {
    const answer = await request('messages', { body: { content, language: config.language, session_id: state.id ?? null } })
    if (typeof answer?.reply !== 'string' || (answer.session_id != null && !validId(answer.session_id))) throw new Error()
    state.id = answer.session_id ?? state.id
    if(!floating) loadSessions()
    return answer
  }

  async function send() {
    if (submit.disabled || sending || input.readOnly) return
    const content = input.value.trim()
    if (!content) return
    sending = true
    updateInput()
    replace.replaceChildren()
    speech.replaceChildren()
    status.replaceChildren()
    welcome.hidden = true
    const question = { role: 'user', content: display(content) }
    appendRow(question)
    const bubble = feed.lastChild
    const wait = el('div', 'bt-wait')
    wait.append(icon('book'), el('i'), el('i'), el('i'), label('loading'))
    feed.append(wait)
    follow()
    try {
      const path = chatPath(content, state)
      const plan = path === transactions && !state.pending && splitScoreReminder(content)
      let row
      if (plan) {
        row = await runScoreReminder(plan, q => queryTransaction(q,
          AbortSignal.any([signal, AbortSignal.timeout(12000)])), studentMessage)
        if (signal.aborted) return
      }
      if (!row && path === transactions) {
        const answer = await queryTransaction(content)
        row = { role: 'assistant', transaction: true, reply: display(answer), pending: state.pending }
      }
      if (!row && path === specialized) {
        const answer = await studentMessage(requiresCare(content) ? content : reminderOnly(content) || content)
        if (config.model_session_only || !state.config || !shouldFallbackToButler(answer)) {
          const { message_id, intent, reply, data, actions, suggestions, resources, notice } = answer
          row = { role: 'assistant', question: question.content, privateCare: isCare(answer),
            message_id, intent, reply, data, actions, suggestions, resources, notice }
        }
      }
      if (!row) {
        if (!state.config || config.model_session_only) throw new Error()
        const result = await api(naturalChat, { token, signal, body: butlerRequest(content, config.language, state) })
        if (!display(result?.answer)) throw new Error()
        state.butlerConversation = result.conversation_id || ''
        row = { role: 'assistant', reply: display(result.answer) }
      }
      appendRow(row)
      state.rows.push(question, row)
      const selected = row.data?.signup_event_id
      const events = row.data?.events
      if (row.intent === 'event_query' && !row.privateCare && selected && Array.isArray(events)
          && events.length === 1 && events[0]?.id === selected && events[0].registration_open === true) {
        void onEventSignup(selected)
      }
      input.value = ''
    } catch (error) {
      if (signal.aborted) return
      if (error.status === 401) return expire()
      bubble.remove()
      if (error.status === 409 && state.pending) {
        state.pending = null
        feed.querySelector('.chat-confirm')?.remove()
        input.value = ''
        status.textContent = display(error.reason) || '预览已失效或记录有变，请重新核对。'
        return
      }
      welcome.hidden = !!state.rows.length
      const reason = [403, 409, 503].includes(error.status) ? display(error.reason) : ''
      status.replaceChildren(label('failed'), reason ? document.createTextNode(reason) : control('retry', send))
    } finally {
      wait.remove()
      sending = false
      if (!signal.aborted) {
        updateInput()
        follow()
      }
    }
  }

  function modal(key) {
    if (mobile.matches) toggleSide(false)
    voice.stop()
    const close = control('close', () => dialog.close(), 'close', true)
    close.className = 'close'
    dialog.setAttribute('aria-label', t[key])
    dialog.replaceChildren(label(key, 'h2'), close)
    if (!dialog.open) dialog.showModal()
  }
  function settings() {
    modal('settings')
    const select = el('select')
    populate(select)
    const links = el('details')
    links.append(label('ledgers', 'summary'))
    for (const key of pages) {
      const a = label(key, 'a')
      a.href = '#student/' + key
      links.append(a)
    }
    dialog.append(select, label('mic', 'h3'), label('disclosure', 'p'),
      label(window.isSecureContext ? 'secure' : 'insecure', 'small'))
    if (window.isSecureContext && voice.state === 'unsupported') dialog.append(label('unsupported', 'p'))
    if (config.ui.notice) dialog.append(el('p', '', config.ui.notice))
    if (languageError.childElementCount) dialog.append(label('offline'))
    dialog.append(links)
  }
  function showMemories() {
    modal('memories')
    const tabs = el('div', 'bt-tabs')
    const list = el('div')
    const info = el('div', 'bt-alert')
    info.setAttribute('role', 'status')
    const clear = control('clear', () => remove())
    clear.className = 'bt-danger'
    dialog.append(tabs, info, list, clear)
    let current, seq = 0, writing = false
    for (const key of ['active', 'proposed', 'all']) tabs.append(control(key, () => load(key)))

    async function load(key) {
      if (writing) return
      const index = ++seq
      current = key
      for (const button of tabs.children) button.setAttribute('aria-pressed', String(button.firstChild.dataset.label === key))
      info.replaceChildren(label('loading'))
      list.replaceChildren()
      clear.hidden = true
      try {
        const { items } = await request('memories?status=' + key)
        if (index !== seq || !list.isConnected) return
        info.replaceChildren()
        if (!items.length) list.append(label('empty'))
        for (const item of items) {
          if (!validId(item.id)) continue
          const entry = el('div', 'bt-entry')
          entry.append(el('p', '', display(item.content)))
          if (item.status === 'proposed') {
            entry.append(control('confirm', () => save(item, 'confirm')), control('reject', () => save(item, 'reject')))
          }
          if (item.status === 'active') entry.append(control('correct', () => edit(item)))
          if (item.status !== 'deleted') entry.append(control('remove', () => remove(item)))
          list.append(entry)
        }
        clear.hidden = false
      } catch {
        if (index === seq) info.replaceChildren(label('error'), control('retry', () => load(key)))
      }
    }
    function review(prompt, content, accept) {
      clear.hidden = true
      info.replaceChildren()
      list.replaceChildren(label(prompt, 'strong'), el('p', '', display(content)),
        control('confirm', accept), control('cancel', () => load(current)))
    }
    function remove(item) {
      review(item ? 'forget' : 'purge', item?.content, () => save(item, 'delete'))
    }
    function edit(item) {
      const field = el('textarea')
      field.value = display(item.content)
      field.maxLength = 200
      field.setAttribute('aria-label', t.correct)
      const preview = control('preview', () => save(item, 'correct', { content: field.value.trim(), confirmed: false }))
      clear.hidden = true
      info.replaceChildren()
      list.replaceChildren(field, preview, control('cancel', () => load(current)))
      field.focus()
    }
    async function save(item, action, body) {
      if (writing) return
      writing = true
      info.replaceChildren(label('loading'))
      const buttons = dialog.querySelectorAll('button:not(.close),textarea')
      buttons.forEach(b => { b.disabled = true })
      const base = 'memories' + (item ? '/' + item.id : '')
      try {
        const result = action === 'delete' ? await request(base, { method: 'DELETE' })
          : await request(base + '/' + action, { method: 'POST', body })
        if (!list.isConnected || !dialog.open) return
        if (action === 'correct' && (result?.confirmed !== body.confirmed || result.supersedes_id !== item.id)) throw new Error()
        if (body?.confirmed === false) {
          if (!result.content || display(result.content) !== result.content) throw new Error()
          review('preview', result.content, () => save(item, 'correct', { content: result.content, confirmed: true }))
          return
        }
        writing = false
        load(current)
      } catch { info.replaceChildren(label('error')) }
      finally {
        writing = false
        buttons.forEach(b => { b.disabled = false })
      }
    }
    load('active')
  }

  translate()
  drawRows()
  onStudentLanguage(signal, code => {
    if (code !== config.language || (switching && floating)) changeLanguage(code)
  })
  const preferred = studentLanguage()
  if (!state.config || (preferred && preferred !== config.language)) {
    changeLanguage(preferred || undefined)
  }
  if(!floating) request('popular-questions').then(({ items }) => {
    if (Array.isArray(items)) {
      popular = items
      drawChips()
    }
  }).catch(() => {}) // 热门统计不可用时继续使用当前语言模板。
}
