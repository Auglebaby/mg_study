import { action, button, el, errorNote } from './hub-ui.js'
import { safeText } from './storage.js'

const topics = { daily_life:'日常生活', transport:'交通', medical:'医疗', emergency:'应急', other:'其他' }
const url = 'life/forum/'
const posts = url + 'posts'
const pageSize = 12
const valid = id => Number.isSafeInteger(id) && id > 0
const label = (tag, value, cls = '') => {
  const item = el(tag, '', cls)
  item.textContent = safeText(value)
  return item
}

function filter(title, key, options) {
  const select = el('select')
  select.name = key
  select.setAttribute('aria-label', title)
  select.add(new Option(title, ''))
  for (const [value, text] of options) select.add(new Option(safeText(text), value))
  return select
}

export function renderCircle(root, ctx, inspect) {
  const { request, signal } = ctx
  const panel = el('section', '', 'circle-board')
  const bar = el('div', '', 'circle-bar')
  const search = el('form', '', 'circle-search')
  const keyword = el('input')
  keyword.type = 'search'
  keyword.placeholder = '搜索标题或正文'
  keyword.setAttribute('aria-label', '搜索标题或正文')
  const country = filter('全部国家或地区', 'country', [])
  const category = filter('全部分类', 'category', Object.entries(topics))
  const submit = el('button', '搜索', 'hub-primary')
  submit.type = 'submit'
  const mine = el('input')
  mine.type = 'checkbox'
  const mineLabel = el('label', '只看我的', 'circle-mine')
  mineLabel.prepend(mine)
  const count = el('span', '正在读取帖子…')
  count.role = 'status'
  const notice = el('div', '', 'circle-notice')
  const feed = el('div', '', 'circle-feed')
  const pager = el('div', '', 'circle-pager')
  const newPost = button('发布帖子', () => editPost(newPost), 'hub-primary')
  newPost.disabled = true
  const inbox = button('我的私信', () => {
    const heading = root.closest('.hub').querySelector('.hub-block .hub-head h3')
    if (heading) {
      heading.tabIndex = -1
      heading.focus()
      heading.scrollIntoView({block:'center'})
    }
  })
  bar.append(count, mineLabel, inbox, newPost)
  search.append(keyword, country, category, submit)
  panel.append(search, bar, notice, feed, pager)
  root.append(panel)
  let revision = 0, ready = false, offset = 0
  const active = () => !signal.aborted && panel.isConnected

  // 复用门户预览、确认与写入回执。编辑时保留原帖的可见性。
  function perform(trigger, spec) {
    inspect(trigger, spec.label, {}, [spec])
  }
  function editPost(trigger, item) {
    const visibility = ready ? { public:'公开，其他同学可回复', private:'仅自己可见' } : { private:'仅自己可见' }
    const fields = [
      ['title','标题','text',true,item?.title], ['content','正文','memo',true,item?.content],
      ['category','分类',topics,true,item?.category || category.value],
      ['country','国家或地区','text',true,item?.country || country.value],
      ['visibility','可见范围',visibility,true,item?.visibility || (ready ? 'public' : 'private')]
    ]
    perform(trigger, item ? action('编辑帖子', posts+'/'+item.id, fields, 'PUT') : action('发布帖子', posts, fields))
  }
  function author(row, kind) {
    if (row.is_mine) return el('span','我','circle-avatar')
    const path = url+'private/contact/'+kind+'/'+row.id
    const avatar = button(Array.from(safeText(row.nickname||'同'))[0]||'同', () => {
      inspect(avatar, '同学资料', {}, [], async () => {
        const p = await request(path+'/profile')
        const chat = p.chat || {}
        const profile = {title:p.nickname || '社区同学', description:'公开发帖 '+Number(p.post_count)+' 篇',
          notice:chat.notice || '请勿向陌生人转账或透露验证码。'}
        const send = action('发私信', path, [['content','私信内容','memo',true,'']])
        return [profile, chat.can_send === true ? [send] : []]
      })
    },'circle-avatar')
    avatar.setAttribute('aria-label',kind === 'post' ? '查看发帖人资料' : '查看回复人资料')
    avatar.title = '查看同学资料与私信'
    return avatar
  }
  function controls(row, kind) {
    const box = el('div','','circle-controls')
    if (!row.is_mine) return box
    const isPost = kind === 'post'
    const path = (isPost ? posts : url+'replies')+'/'+row.id
    if (row.can_edit && (ready || (isPost && row.visibility === 'private'))) {
      const edit = button('编辑', () => isPost ? editPost(edit, row)
        : perform(edit, action('编辑回复',path,[['content','回复内容','memo',true,row.content]],'PUT')))
      box.append(edit)
    }
    if (row.can_delete) {
      const name = isPost ? '删除帖子' : '删除回复'
      const remove = button('删除', () => inspect(remove, name, {title:row.title,content:row.content},
        [action(name,path,[],'DELETE')]))
      box.append(remove)
    }
    return box
  }
  function byline(row, kind) {
    const line = el('div','','circle-byline')
    const stamp = String(row.update_time || row.create_time || '').slice(0,16).replace('T',' ')
    line.append(author(row,kind),label('span',row.is_mine ? '我的'+(kind==='post'?'帖子':'回复') : row.nickname || '社区同学',row.is_mine || !row.nickname ? 'own-label' : ''),
      label('time',stamp),controls(row,kind))
    return line
  }
  function article(post, expanded) {
    const item = el('article','','circle-post')
    const head = byline(post,'post')
    const meta = el('div','','circle-meta')
    const isPublic = post.visibility === 'public'
    meta.append(label('span',post.country),label('span',topics[post.category] || '其他'),
      el('span',isPublic ? '公开' : '仅自己可见', isPublic ? '' : 'circle-private'))
    item.append(head,label('h3',post.title),meta,label('p',post.content,'circle-copy'))
    if (!isPublic) return item
    const replies = el('div','','circle-replies')
    replies.hidden = true
    const toggle = button('查看回复（'+Number(post.reply_count || 0)+'）', () => {
      if (replies.hidden) loadReplies()
      else {
        replies.hidden = true
        toggle.setAttribute('aria-expanded','false')
        toggle.textContent = '查看回复（'+Number(post.reply_count || 0)+'）'
      }
    })
    toggle.setAttribute('aria-expanded','false')
    async function loadReplies(initial) {
      toggle.disabled = true
      replies.hidden = false
      toggle.setAttribute('aria-expanded','true')
      toggle.textContent = '收起回复'
      replies.replaceChildren(el('p','正在读取回复…'))
      try {
        const detail = initial || await request(posts+'/'+post.id)
        if (!active() || !item.isConnected) return
        if (detail.visibility !== 'public') return load(0)
        const rows = (detail.replies || []).filter(r => valid(r.id) && r.status !== 'deleted')
        replies.replaceChildren()
        post.reply_count = rows.length
        if (!rows.length) replies.append(el('p','暂时还没有回复。'))
        for (const r of rows) {
          const entry = el('div','','circle-reply')
          entry.append(byline(r,'reply'),label('p',r.content,'circle-copy'))
          replies.append(entry)
        }
        if (ready) {
          const respond = button('回复帖子', () => perform(respond,action('回复帖子',posts+'/'+post.id+'/replies',
            [['content','回复内容','memo',true,'']])), 'hub-primary')
          replies.append(respond)
        }
      } catch (err) {
        replies.replaceChildren()
        if (err.status === 404) item.replaceChildren(el('p','此帖已不可见。'))
        else errorNote(replies,err,()=>loadReplies())
      } finally { toggle.disabled = false }
    }
    item.append(toggle,replies)
    if (expanded) queueMicrotask(()=>loadReplies(post))
    return item
  }

  async function load(start = 0, topic = null) {
    const current = ++revision
    const params = new URLSearchParams({limit:pageSize,offset:start})
    for (const [key, value] of [['keyword',keyword.value.trim()],['country',country.value],['category',category.value]]) {
      if (value) params.set(key,value)
    }
    if (mine.checked) params.set('mine','true')
    count.textContent = '正在读取帖子…'
    pager.replaceChildren()
    newPost.disabled = true
    try {
      const result = await request(posts+'?'+params)
      if (!active() || current !== revision) return
      offset = start
      ready = result.public_ready === true
      newPost.disabled = false
      notice.textContent = ready ? '公开帖可供同学查看和回复。请勿发布个人联系方式或证件信息。'
        : '公开内容审核暂未开启。可浏览帖子、私信同学，或将新帖保存为仅自己可见。'
      if (topic) {
        const back = button('查看全部帖子', () => location.hash = 'student/forum')
        pager.append(back)
        const post = await request(posts+'/'+topic)
        if (!active() || current !== revision) return
        if (!valid(post?.id) || post.visibility !== 'public' || String(post.id) !== topic) throw {status:404}
        count.textContent = '来自管家的推荐'
        feed.replaceChildren(article(post,true))
        return
      }
      const items = (result.items || []).filter(p => valid(p?.id) && p.status !== 'deleted'
        && (p.visibility === 'public' || (p.is_mine && p.visibility === 'private')))
      const total = Number(result.total || 0)
      count.textContent = (mine.checked ? '我的帖子' : '最新帖子')+' · '+total
      feed.replaceChildren(...items.map(p => article(p,false)))
      if (!items.length) feed.append(el('p','没有找到帖子，试试其他关键词或地区。'))
      if (offset > 0) pager.append(button('上一页', () => load(offset-pageSize)))
      if (offset+pageSize < total) pager.append(button('下一页', () => load(offset+pageSize)))
    } catch (err) {
      if (!active() || current !== revision) return
      count.textContent = '无法读取帖子'
      feed.replaceChildren()
      errorNote(feed,err,()=>load(start,topic))
    }
  }
  function searchPosts() {
    if (ctx.topic) history.replaceState(null,'','#student/forum')
    ctx.topic = null
    load()
  }
  search.onsubmit = e => { e.preventDefault(); searchPosts() }
  country.onchange = category.onchange = mine.onchange = searchPosts
  request(url+'countries').then(data => {
    if (active()) for (const value of data.items) country.add(new Option(safeText(value),value))
  }).catch(err => { if (active()) errorNote(search,err) })
  load(0,ctx.topic)
}
