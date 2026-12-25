/* 企微入口只使用当前网关。一次性票据先从地址栏移除，登录态仅保留在当前页面。 */
'use strict';

const wecomEntry = (() => {
  const params = new URLSearchParams(location.search);
  if (!params.has('wecom_ticket') && params.get('wecom') !== '1') return null;
  const tickets = params.getAll('wecom_ticket');
  const entry = { ticket: tickets.length === 1 ? tickets[0] : '', tab: params.get('tab'),
    view: params.get('view'), session: Number(params.get('session_id')) };
  history.replaceState(null, '', location.pathname + '?wecom=1');
  return entry;
})();

function wecomStatus(message) {
  document.getElementById('appView').style.display = 'none';
  const login = document.getElementById('loginView');
  login.style.display = 'flex';
  login.innerHTML = '<div class="login-card"><h1>镁学助手</h1><p role="status"></p></div>';
  login.querySelector('p').textContent = message;
}

if (wecomEntry) wecomStatus('正在验证企业微信身份…');

async function wecomApi(path, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (state.sharedToken) headers['X-Session-Token'] = state.sharedToken;
  const res = await fetch(path, {
    method: body === undefined ? 'GET' : 'POST', headers, redirect: 'error', cache: 'no-store',
    body: JSON.stringify(body),
  });
  const result = await res.json().catch(() => null);
  if (res.status === 401 && state.sharedToken) doLogout();
  if (!res.ok || result?.code !== 0) throw new Error('请求未完成，请检查登录状态或稍后重试。');
  return result.data;
}

async function enterWecom() {
  const ticket = wecomEntry.ticket;
  wecomEntry.ticket = '';
  const expired = '链接已失效或已使用，请从企业微信重新打开。';
  if (!ticket || ticket.length > 256) return wecomStatus(expired);
  try {
    const profile = await wecomApi('/api/junqin/wecom/h5-bridge/exchange', { ticket });
    if (!profile?.session_token || !profile.user_id) throw new Error();
    state.sharedToken = profile.session_token;
    state.user = await api('GET', '/auth/me');
    const guardian = isGuardian() && ['parent', 'guardian', 'guardian_parent'].includes(state.user.role_code);
    if (String(state.user.id) !== String(profile.user_id) || !(isStudent() || guardian)) throw new Error();
    state.view = wecomEntry.view || String(profile.view || '').replace(/^qimei_/, '');
    if (state.view === 'chat' && isStudent() && Number.isSafeInteger(wecomEntry.session) && wecomEntry.session > 0) {
      state.chat.sessionId = wecomEntry.session;
    }
    if (state.view === 'workspace' && ['profile', 'materials', 'tasks'].includes(wecomEntry.tab)) {
      state.workspaceTab = wecomEntry.tab;
    }
    if (state.view === 'lifecycle' && ['offers', 'predeparture'].includes(wecomEntry.tab)) {
      state.lifecycleTab = wecomEntry.tab;
    }
    document.getElementById('logoutBtn')?.addEventListener('click', doLogout);
    window.addEventListener('pagehide', doLogout, { once: true });
    enterApp();
  } catch {
    state.sharedToken = null;
    state.user = null;
    wecomStatus('无法验证身份。请检查网络，并从企业微信重新打开链接。');
  }
}

async function viewWecomInbox(offset = 0) {
  if (!state.sharedToken || !isStudent()) return noAccess();
  const [items, answers] = await Promise.all([
    wecomApi('/api/wenhao/messages?offset=' + offset).catch(() => null),
    api('GET', '/chat/answers').catch(() => null),
  ]);
  if (state.view !== 'inbox') return;
  const notices = Array.isArray(items) ? items : [];
  const unread = notices.filter(row => !row.read_time).length;
  mainEl().innerHTML = '<section class="card wecom-inbox"><h2>消息中心</h2>' +
    (Array.isArray(items) ? '<p class="muted" role="status">本页 ' + unread + ' 条未读</p>' : '') +
    (notices.length ? notices.map(row => '<article class="ws-row"><div><strong>' + esc(row.title) +
      '</strong><p>' + esc(row.content) + '</p><small>' + esc(fmt(row.sent)) + '</small></div>' +
      (row.read_time ? '<span>已读</span>' : '<button class="btn" data-read="' + esc(row.id) + '">标为已读</button>') +
      '</article>').join('') : emptyHtml(items ? '暂无消息' : '消息暂时无法加载，请稍后刷新。')) +
    (offset ? '<button class="btn" data-page="-100">上一页</button>' : '') +
    (notices.length === 100 ? '<button class="btn" data-page="100">下一页</button>' : '') + '</section>' +
    '<section class="card wecom-inbox"><h2>老师答复</h2>' +
    (Array.isArray(answers) && answers.length ? answers.map(row =>
      '<article class="ws-row"><div><strong>' + esc(row.question) + '</strong><p>' + esc(row.answer) +
      '</p><small>' + esc(fmt(row.time)) + '</small></div></article>').join('')
      : emptyHtml(answers ? '暂无老师答复' : '答复暂时无法加载，请稍后刷新。')) + '</section>';
  bind(mainEl(), '[data-read]', 'click', async btn => {
    if (!/^[1-9]\d*$/.test(btn.dataset.read)) return;
    btn.disabled = true;
    try {
      await wecomApi('/api/wenhao/messages/' + btn.dataset.read + '/read', {});
      await viewWecomInbox(offset);
    } catch (e) { btn.disabled = false; toast(e.message, 'error'); }
  });
  bind(mainEl(), '[data-page]', 'click', btn =>
    viewWecomInbox(offset + Number(btn.dataset.page)).catch(e => toast(e.message, 'error')));
}

async function loadStudentSchedule(root) {
  const [reminders, exams] = await Promise.all([
    api('GET', '/academic/custom-reminders').catch(() => null),
    api('GET', '/academic/exam-applications').catch(() => null),
  ]);
  if (!root.isConnected) return;
  function listing(result, render) {
    if (!Array.isArray(result?.items)) return emptyHtml('暂时无法加载，请稍后刷新。');
    return result.items.map(render).join('') || emptyHtml('暂无记录');
  }
  root.innerHTML = '<h2>我的提醒</h2>' + listing(reminders, row =>
    '<article class="ws-row"><div><strong>' + esc(row.title) + '</strong><p>' +
    esc(fmt(row.local_time)) + ' ' + esc(row.timezone) + ' · ' + esc(row.status_label) + '</p></div>' +
    (row.status === 'pending' && row.source === 'custom' ? '<button class="btn" data-cancel-reminder="' +
      esc(row.id) + '">取消提醒</button>' : '') + '</article>') +
    '<h2>考试申请</h2><p class="muted">此处显示服务申请进度，正式报名结果请向考点核实。</p>' +
    listing(exams, row => '<article class="ws-row"><div><strong>' + esc(row.exam_name) +
      '</strong><p>' + esc(row.exam_date || '日期待定') + ' · ' + esc(row.status_label) + '</p></div>' +
      (row.status === 'submitted' ? '<div class="sec-actions"><button class="btn" data-exam="' +
        esc(row.id) + '" data-action="reschedule">改期</button><button class="btn" data-exam="' +
        esc(row.id) + '" data-action="cancel">取消申请</button></div>' : '') + '</article>');
  bind(root, '[data-cancel-reminder], [data-exam]', 'click', async btn => {
    const id = btn.dataset.exam || btn.dataset.cancelReminder;
    const label = btn.closest('article').querySelector('strong').textContent;
    const reschedule = btn.dataset.action === 'reschedule';
    const date = reschedule ? prompt('新考试日期（年-月-日）') : '';
    if (reschedule && !date) return;
    const question = reschedule ? '将「' + label + '」改到 ' + date + '？'
      : btn.dataset.exam ? '取消「' + label + '」的服务申请？' : '停止「' + label + '」后续所有提醒？';
    if (!confirm(question)) return;
    const path = btn.dataset.exam ? '/academic/exam-applications/' + id + '/' + btn.dataset.action
      + (reschedule ? '?exam_date=' + encodeURIComponent(date) : '') : '/academic/custom-reminders/' + id + '/cancel';
    btn.disabled = true;
    try {
      await api('POST', path);
      await loadStudentSchedule(root);
    } catch (e) { btn.disabled = false; toast(e.message, 'error'); }
  });
}

function mediaLink(item) {
  if (String(item.owner_user_id) !== String(state.user.id) || !/^[a-f0-9]{32}$/.test(item.file_id)) {
    throw new Error('文件归属无效，请重新选择。');
  }
  const url = new URL(item.download_url, location.origin);
  if (url.origin !== location.origin || url.username || url.password ||
      url.pathname !== '/api/junqin/wecom/media/' + item.file_id ||
      !/^[a-f0-9]{64}$/.test(url.searchParams.get('sig') || '')) {
    throw new Error('文件链接无效，请核对企微网关地址。');
  }
  return url.href;
}

async function attachWecomMedia(body) {
  const link = body.querySelector('#wsf_file_url');
  const title = body.querySelector('#wsf_title');
  const save = body.querySelector('#wsFormSave');
  link.closest('.form-field').insertAdjacentHTML('beforebegin',
    '<div class="form-field"><label for="wxFile">本机文件</label><input id="wxFile" type="file">' +
    '<label for="wxRecent">或选择近期企微文件</label><select id="wxRecent"><option value="">请选择</option></select>' +
    '<small role="status">选择后请核对标题，点击提交才会登记材料。</small></div>');
  const file = body.querySelector('#wxFile');
  const recent = body.querySelector('#wxRecent');
  const hint = recent.nextElementSibling;
  function selectItem(item) {
    link.value = mediaLink(item);
    if (!title.value) title.value = item.filename;
    hint.textContent = '已选择 ' + item.filename + '，请确认后提交。';
  }
  file.onchange = async () => {
    const selected = file.files[0];
    if (!selected) return;
    recent.value = link.value = '';
    if (selected.size > 10 * 1024 * 1024) {
      file.value = '';
      hint.textContent = '请选择不超过 10 MB 的文件。';
      return;
    }
    file.disabled = recent.disabled = save.disabled = true;
    hint.textContent = '正在上传文件…';
    try {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(',')[1]);
        reader.onerror = () => reject(new Error('无法读取文件'));
        reader.readAsDataURL(selected);
      });
      selectItem(await wecomApi('/api/junqin/wecom/media/upload', {
        filename: selected.name, content_type: selected.type || 'application/octet-stream',
        data_base64: data, purpose: 'student_material',
      }));
    } catch (e) {
      file.value = '';
      hint.textContent = '上传失败，请检查文件类型和大小后重试。';
    } finally { file.disabled = recent.disabled = save.disabled = false; }
  };
  try {
    const items = await wecomApi('/api/junqin/wecom/media');
    items.forEach((item, i) => recent.add(new Option(item.filename, String(i))));
    recent.onchange = () => {
      file.value = link.value = '';
      if (recent.value === '') return;
      try { selectItem(items[Number(recent.value)]); } catch (e) { hint.textContent = e.message; }
    };
  } catch { recent.options[0].textContent = '暂时无法加载近期文件'; }
}
