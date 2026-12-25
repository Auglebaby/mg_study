import { navGlyph } from './student-nav.js'
import { locales } from './voice.js'
import { languages, terms } from './student-terms.js'

const names = {zh:'中文', en:'English', de:'Deutsch', fr:'Français', ja:'日本語',
  ko:'한국어', es:'Español', it:'Italiano', pt:'Português', ru:'Русский'}
const preference = 'portal:student:language'
const changed = 'student-language-change'
let current

export function studentLanguage() {
  if (!current) {
    try {
      const saved = localStorage.getItem(preference)
      if (Object.hasOwn(locales, saved)) current = saved
    } catch { /* Storage is optional. */ }
  }
  return current
}

export function setStudentLanguage(code) {
  if (!Object.hasOwn(locales, code) || current === code) return
  current = code
  try { localStorage.setItem(preference, code) } catch { /* Keep the tab preference. */ }
  window.dispatchEvent(new CustomEvent(changed, {detail:code}))
}

export function onStudentLanguage(signal, callback) {
  window.addEventListener(changed, event => callback(event.detail), {signal})
}

// Only match known UI phrases and the templates emitted by the student views.
// Unrecognised strings (including the variable part of a greeting) stay verbatim.
export function studentText(source, code) {
  const column = languages.indexOf(code)
  if (column < 0 || !source) return source
  const word = key => Object.hasOwn(terms,key) ? terms[key][column] : undefined
  const cjk = code === 'ja'
  const part = text => {
    const direct = word(text)
    if (direct) return direct
    if (text === '，') return cjk ? '、' : ', '
    if (text === '，请及时查看。') return (cjk ? '。' : '. ') + part(text.slice(1))
    if (text === '[V1] M4-03 · Dify 摘要') return '[V1] M4-03 · Dify '+word('摘要')
    if (text.includes(' · ')) return text.split(' · ').map(part).join(' · ')
    const phrase = text.match(/^(.+?)([。…])$/)
    if (phrase && word(phrase[1])) {
      const v = word(phrase[1])
      return v + (/[.。…!?！？]$/.test(v) ? '' : phrase[2] === '…' ? '…' : cjk ? '。' : '.')
    }
    let m = text.match(/^(夜深了|早上好|中午好|下午好|晚上好)，(.+)$/)
    if (m) return word(m[1]) + (cjk ? '、' : ', ') + (m[2] === '同学' ? word('同学') : m[2])
    m = text.match(/^(\d{4})年(\d+)月(\d+)日星期[一二三四五六日]$/)
    if (m) return new Intl.DateTimeFormat(locales[code],{dateStyle:'full', timeZone:'UTC'})
      .format(Date.UTC(+m[1],+m[2]-1,+m[3]))
    m = text.match(/^(今天|明天|\d\d\/\d\d)( \d\d:\d\d)?\s*(截止)?$/)
    if (m) return (m[3] ? word('截止')+' ' : '')+(word(m[1])||m[1])+(m[2]||'')
    m = text.match(/^第 (\d+) 版$/)
    if (m) return word('版本')+' '+m[1]
    m = text.match(/^(\d+) 项(待办)?$/)
    if (m) return m[1]+(m[2] || cjk ? '' : ' ')
    m = text.match(/^(展开全部|展开其余|同校|其余|公开发帖) (\d+) [项条篇]$/)
    if (m) return word(m[1])+' ('+m[2]+')'
    m = text.match(/^查看回复（(\d+)）$/)
    if (m) return word('查看回复')+' ('+m[1]+')'
    m = text.match(/^(\d+(?:\.\d+)?) 分$/)
    if (m) return m[1]+' '+word('分')
    m = text.match(/^(记录|单号|阶段|已读取|截止日期|已评价|请假单|工单|回复|处理结果|分类|最终分类与摘要)[ 　](.+)$/)
    if (m) return word(m[1])+' '+(m[1]==='已评价' ? part(m[2]) : m[2])
    m = text.match(/^(申请进度|记录)(暂时无法读取，请稍后重试。)$/)
    if (m) return word(m[1])+' — '+part(m[2])
    m = text.match(/^(\d{4}-\d\d-\d\d \d\d:\d\d) 至 (\d{4}-\d\d-\d\d \d\d:\d\d)$/)
    if (m) return m[1]+' – '+m[2]
    m = text.match(/^(\d{4}-\d\d-\d\d \d\d:\d\d) 前$/)
    if (m) return word('截止')+' '+m[1]
    if (text.startsWith('未提交。')) return part('未提交。')+' '+text.slice(4)
    m = text.match(/^打开(.+)$/)
    if (m && word(m[1])) return word('打开')+' '+word(m[1])
    m = text.match(/^(.+?)（(必填|可选)）$/)
    if (m && word(m[1])) return word(m[1])+' ('+word(m[2])+')'
    m = text.match(/^(.+)暂时无法读取。$/)
    if (m) return m[1].split('、').map(part).join(', ')+' — '+word('暂时无法读取')
    m = text.match(/^(.+)成功。$/)
    if (m && word(m[1])) return word(m[1])+' ✓'
    return text
  }
  return source.replace(/^(\s*)(.*?)(\s*)$/u, (_,left,text,right)=>left+part(text)+right)
}

const excluded = 'script,style,textarea,[contenteditable],[translate=no],.student-language,#user summary,.brand,'+
  '.circle-copy,.circle-post>h3,.circle-byline>span:not(.circle-avatar):not(.own-label),.sd-initial,.sd-shield,'+
  '.sd-team .sd-info b,.record p,.sd-news .sd-info b,.sd-archive .sd-info b'
const privateFields = new Set(['内容','最近消息','自述','学生意见','监护人意见','意见','修改意见','个人经历','职业目标','备注','回复内容','处理结果','反馈','邮件节选','邮件主题','说明','摘要','标题','名称','原因','提问','材料说明','提醒内容'])
const attributes = ['title','placeholder','aria-label','alt','data-label']

export function installStudentLanguage(center, signal) {
  const user = document.querySelector('#user')
  const mast = user.closest('.mast')
  const picker = document.createElement('label')
  picker.className = 'student-language'
  const caption = document.createElement('span')
  caption.setAttribute('aria-hidden','true')
  const select = document.createElement('select')
  for (const [code,name] of Object.entries(names)) select.add(new Option(name,code))
  select.onchange = () => setStudentLanguage(select.value)
  if(mast.querySelector('.sd-tabs')) picker.append(navGlyph('globe'))
  picker.append(caption, select)
  user.prepend(picker)
  const roots = [center, mast, document.querySelector('#owl-menu'), document.querySelector('#owl')].filter(Boolean)
  const originals = new WeakMap()
  let code
  function update(node, key, value) {
    if (key === 'text' && node.parentElement?.matches('dd > div')) {
      const field = node.parentElement.parentElement.previousElementSibling?.firstChild
      if (privateFields.has(originals.get(field)?.text?.source ?? field?.data)) return
    }
    const cache = originals.get(node) || {}
    const previous = cache[key]
    const source = previous?.result === value ? previous.source : value
    const result = studentText(source,code)
    if (value === result) return
    cache[key] = {source,result}
    originals.set(node,cache)
    if (key === 'text') node.data = result
    else node.setAttribute(key,result)
  }
  function visit(node) {
    if (node.nodeType === 3) {
      if (node.parentElement?.tagName === 'OPTION' && !node.parentElement.hasAttribute('value')) return
      update(node,'text',node.data)
    } else if (node.nodeType === 1 && !node.matches(excluded)) {
      for (const key of attributes) if (node.hasAttribute(key)) update(node,key,node.getAttribute(key))
      for (const child of node.childNodes) visit(child)
    }
  }
  // Detail sheets, loading states and lazy tabs mount after the initial render.
  // Work on added nodes only. Never replace a control or its value.
  const observer = new MutationObserver(records => {
    for (const r of records) {
      const parent = r.target.nodeType === 1 ? r.target : r.target.parentElement
      if (!parent?.isConnected || parent.closest(excluded)) continue
      if (r.type === 'childList') for (const child of r.addedNodes) visit(child)
      else if (r.type === 'characterData') visit(r.target)
      else if (parent.hasAttribute(r.attributeName)) update(parent,r.attributeName,parent.getAttribute(r.attributeName))
    }
  })
  function switchTo(next) {
    code = next
    select.value = code
    caption.textContent = (code === 'zh' ? '中文' : code.toUpperCase())+' ▾'
    select.setAttribute('aria-label', studentText('语言',code))
    select.title = names[code]
    center.lang = picker.lang = locales[code]
    const tabs = mast.querySelector('.sd-tabs')
    if (tabs) tabs.lang = locales[code]
    mast.dataset.studentLang = code
    observer.disconnect()
    for (const root of roots) {
      visit(root)
      observer.observe(root,{subtree:true,childList:true,characterData:true,attributeFilter:attributes})
    }
  }
  switchTo(studentLanguage() || 'zh')
  onStudentLanguage(signal,switchTo)
  signal.addEventListener('abort',()=>{
    observer.disconnect()
    picker.remove()
    delete mast.dataset.studentLang
    code = 'zh'
    for (const root of roots) if (root !== center) visit(root)
  },{once:true})
}
