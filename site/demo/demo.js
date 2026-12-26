const scopes = {
  progress: '申请进度', documents: '申请文书', tasks: '服务任务', materials: '申请材料',
  applications: '院校申请', communications: '沟通纪要', offers: '录取结果',
  predeparture: '行前准备', fees: '合同费用'
};
const stages = ['规划定位', '背景提升', '申请准备', '申请跟进', '入学准备', '海外成长'];
const records = {
  documents: {
    title: 'AI 文书 · 个人陈述', priority: 1, due: '今天 18:00', action: '确认文书',
    sections: [
      ['申请动机', '在校园河道观测项目中，我第一次发现，两处相距很近的采样点也会记录到截然不同的水温。'],
      ['研究经历', '我整理了三个月的观测记录，和组员一起沿岸复测，补齐了树荫覆盖率这一变量。'],
      ['学习计划', '我希望在环境科学课程中学习空间分析，用更可靠的采样方法研究城市河流。'],
      ['请核对', 'AI 辅助草稿 · 第 2 版。请核实经历和时间，确认后仅标记本地版本。']
    ]
  },
  tasks: {
    title: '核对面试安排', priority: 2, due: '明天 12:00', action: '确认时间',
    sections: [['形式', '线上模拟面试 · 30 分钟'], ['时间', '周五 16:00（北京时间）'], ['准备事项', '准备两分钟的项目介绍，说明个人分工和研究结论。']]
  },
  fees: {
    title: '核对申请服务费', priority: 3, due: '本周五', action: '确认费用',
    sections: [['费用明细', '申请材料整理 ¥ 800 · 文书校对 ¥ 400'], ['合计', '人民币 1,200 元'], ['确认范围', '仅核对示例账单，不会扣款或生成真实订单。']]
  },
  materials: {title: '成绩单与在读证明', sections: [['成绩单', '中英文版本已齐备'], ['在读证明', '已提交，等待审核。']]},
  applications: {title: '青岚学院 · 环境科学', sections: [['学位', '理学硕士'], ['入学季', '2027 年秋季']]},
  communications: {title: '选校沟通纪要', sections: [['本次讨论', '优先考虑提供野外实践和水文建模课程的项目。']]},
  offers: {title: '录取结果', sections: [['通知', '暂无录取通知。']]},
  predeparture: {title: '行前清单', sections: [['行李准备', '核对证件有效期，备份重要资料。']]}
};
let grant = {
  visible_scopes: ['progress', 'documents', 'tasks', 'applications', 'fees'],
  can_confirm_documents: false
};
const confirmed = new Set();
let role = 'student';
let selectedStudent = 0;
try {
  if (sessionStorage.getItem('mg-study:student') === '1') selectedStudent = 1;
} catch {
  // Restricted browsers can still switch students in memory.
}
const workspace = document.querySelector('#workspace');
const feedback = document.querySelector('#feedback');
const drawer = document.querySelector('#inspector');
const roles = document.querySelectorAll('[data-role]');
let origin;

function element(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function button(label, run, className = 'btn') {
  const node = element('button', className, label);
  node.type = 'button';
  node.onclick = run;
  return node;
}

function panel(title, ...children) {
  return element('section', 'panel', element('h2', '', title), ...children);
}

function show(title, ...children) {
  const heading = element('h2', '', title);
  heading.id = 'object-title';
  heading.tabIndex = -1;
  drawer.replaceChildren(element('div', 'sheet',
    element('div', 'section-head', heading, button('关闭', () => drawer.close())), ...children));
  if (!drawer.open) {
    origin = document.activeElement;
    drawer.showModal();
  }
  drawer.scrollTop = 0;
  heading.focus({preventScroll: true});
}

drawer.onclick = event => {
  if (event.target === drawer) drawer.close();
};
drawer.onclose = () => {
  drawer.replaceChildren();
  const fallback = [...workspace.querySelectorAll('[data-object]')].find(
    node => node.dataset.object === origin.dataset.object);
  (origin.isConnected ? origin : fallback || workspace.querySelector('h1')).focus();
};

function finish(message) {
  render();
  feedback.textContent = message;
  drawer.close();
}

function canConfirm(key) {
  return role === 'student' || (role === 'guardian' && key === 'documents' &&
    grant.visible_scopes.includes(key) && grant.can_confirm_documents === true);
}

function inspect(key) {
  const record = records[key];
  const parts = record.sections.map(([label, text]) =>
    element('section', 'part', element('h3', '', label), element('p', '', text)));
  if (record.action && canConfirm(key)) {
    const mark = role + ':' + key;
    if (confirmed.has(mark)) parts.push(element('p', 'signed', '本角色已确认'));
    else parts.push(button('预览并' + record.action, () => {
      show('确认预览', element('h3', '', record.title), ...parts.slice(0, -1),
        element('p', 'signed', '确认后，本角色的记录将从待处理变为已确认。'),
        element('div', 'actions', button('返回核对', () => inspect(key)),
          button(record.action, () => {
            confirmed.add(mark);
            finish(record.title + ' · 已确认，仅本次演示有效。');
          }, 'btn solid')));
    }, 'btn solid'));
  }
  show(record.title, ...parts);
}

function summary(value) {
  return (value.visible_scopes.map(key => scopes[key]).join('、') || '未开放任何板块') +
    '。文书会签：' + (value.can_confirm_documents ? '允许' : '不允许');
}

function authorize(draft = grant) {
  const fields = element('fieldset', 'checks', element('legend', '', '可查看的内容 · 9 项'));
  const boxes = Object.entries(scopes).map(([key, label]) => {
    const box = element('input');
    box.type = 'checkbox';
    box.name = 'visible_scopes';
    box.value = key;
    box.checked = draft.visible_scopes.includes(key);
    fields.append(element('label', '', box, label));
    return box;
  });
  const sign = element('input');
  sign.type = 'checkbox';
  sign.name = 'can_confirm_documents';
  sign.checked = draft.can_confirm_documents;
  const documents = boxes.find(box => box.value === 'documents');
  function sync() {
    sign.disabled = !documents.checked;
    if (sign.disabled) sign.checked = false;
  }
  documents.onchange = sync;
  sync();
  show('A3 监护人授权', element('p', '', '勾选监护人可以查看的板块。关闭文书查看时，会签权限也将取消。'),
    fields, element('label', 'consent', sign, '允许监护人会签文书'),
    button('预览授权变更', () => {
      const next = {
        visible_scopes: boxes.filter(box => box.checked).map(box => box.value),
        can_confirm_documents: documents.checked && sign.checked
      };
      show('授权变更预览', panel('变更前', element('p', '', summary(grant))),
        panel('变更后', element('p', '', summary(next))),
        element('p', 'signed', '确认后立即更新监护人视图。关闭抽屉会放弃本次修改。'),
        element('div', 'actions', button('返回修改', () => authorize(next)), button('确认变更', () => {
          grant = next;
          finish('授权已更新。切换到监护人查看当前开放的板块。');
        }, 'btn solid')));
    }, 'btn solid'));
}

function row(key, detail) {
  const node = button(element('span', '', element('strong', '', records[key].title),
    element('small', '', detail)), () => inspect(key), 'row');
  node.append(element('span', 'arrow'));
  node.dataset.object = key;
  return node;
}

function progress() {
  const list = element('ol', 'timeline');
  stages.forEach((stage, index) => {
    const item = element('li', index < 2 ? 'done' : '', element('span', '', String(index + 1)), stage);
    if (index === 2) item.setAttribute('aria-current', 'step');
    list.append(item);
  });
  const section = panel('申请进度', list);
  section.dataset.scope = 'progress';
  return section;
}

function studentView() {
  const auth = button('A3 监护人授权 · ' + grant.visible_scopes.length + ' 项', () => authorize());
  auth.dataset.object = 'authorization';
  const pending = Object.keys(records)
    .filter(key => records[key].priority && !confirmed.has('student:' + key))
    .sort((a, b) => records[a].priority - records[b].priority).slice(0, 5);
  const queue = panel('待我处理 · ' + pending.length,
    ...pending.map(key => row(key, records[key].due + ' 前')));
  if (!pending.length) queue.append(element('p', '', '已处理全部事项。可在申请档案中回看详情。'));
  const archive = panel('申请档案', ...['applications', 'materials', 'documents', 'tasks', 'fees'].map(
    key => row(key, confirmed.has('student:' + key) ? '已确认' : scopes[key])));
  workspace.append(header('学生中心', '青岚学院 · 环境科学硕士 / 2027 秋季', auth),
    progress(), element('div', 'columns', queue, archive));
}

function guardianView() {
  workspace.append(header('监护人视图', '学生当前开放 ' + grant.visible_scopes.length + ' 个板块'));
  if (!grant.visible_scopes.length) {
    workspace.append(element('p', '', '学生尚未开放任何板块。'));
    return;
  }
  const columns = element('div', 'columns');
  for (const key of grant.visible_scopes) {
    if (key === 'progress') {
      workspace.append(progress());
      continue;
    }
    const state = confirmed.has('guardian:' + key) ? '已确认' : '待会签';
    const section = panel(scopes[key], row(key, canConfirm(key) ? state : '查看详情'));
    section.dataset.scope = key;
    columns.append(section);
  }
  workspace.append(columns);
}

const roster = [
  ['学生甲', '青岚学院 · 环境科学', '正在准备材料', '待安排考前关怀回访', '材料即将到期', '按时响应 12 / 12 · 满意度 4.8 / 5'],
  ['学生乙', '知行学院 · 建筑设计', '作品集已递交', '暂无待跟进事项', '需核对面试时间', '按时响应 8 / 9 · 满意度 4.5 / 5']
];
const staff = {employee: '顾问', team_leader: '班主任', manager: '主管'};

function staffView() {
  const selector = element('select');
  roster.forEach(([name], i) => selector.add(new Option(name, String(i))));
  selector.selectedIndex = selectedStudent;
  selector.onchange = () => {
    selectedStudent = selector.selectedIndex;
    try {
      sessionStorage.setItem('mg-study:student', String(selectedStudent));
    } catch {
      // Storage is optional for the offline demo.
    }
    render();
    workspace.querySelector('select').focus();
  };
  const [, course, application, care, risk, quality] = roster[selectedStudent];
  const cards = element('div', 'columns',
    panel('学生申请中心', element('h3', '', course), element('p', '', application)),
    panel('zenan_service · CRM 推送', element('p', '', 'waiting_api · 等待接口接入，尚未送达。')));
  if (role === 'team_leader' || role === 'manager') {
    cards.append(panel('心理关怀预警', element('p', '', care)), panel('业务高危预警', element('p', '', risk)));
  }
  if (role === 'manager') cards.append(panel('服务质量指标', element('p', '', quality)));
  workspace.append(header(staff[role] + '工作台', '当前角色 · ' + role, element('label', '', '选择学生', selector)), cards);
}

function header(title, subtitle, ...actions) {
  const heading = element('h1', '', title);
  heading.tabIndex = -1;
  return element('div', 'section-head', element('div', '', heading, element('p', '', subtitle)), ...actions);
}

function render() {
  for (const control of roles) control.setAttribute('aria-pressed', String(control.dataset.role === role));
  workspace.replaceChildren();
  feedback.replaceChildren();
  if (role === 'student') studentView();
  else if (role === 'guardian') guardianView();
  else staffView();
}

for (const control of roles) {
  control.onclick = () => {
    role = control.dataset.role;
    render();
  };
}
render();
