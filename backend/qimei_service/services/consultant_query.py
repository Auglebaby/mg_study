"""学生端只读查询。交接单属于学生，具体申请的负责人始终以该申请为准。"""
import re

from sqlalchemy import select

from models import (
    ApplicationProgress, StudentChatMessage, StudentConsultantHandover, StudentTeamMember,
    SysRole, SysUser,
)
from services import assistant_policy as policy


INTENT = "consultant_query"
_PERSON = r"顾问|咨询师|申请老师|留学老师|跟进老师|负责老师|新老师|原老师|对接人"
_OWNER = r"谁|哪位|哪个老师|哪一个|负责人|跟进人|接手人|经办人|联系人"
_CHANGE = r"交接|接手|接管|移交|转交|交给|换人|接替|更换|换了|换成|接收|接任|变更|转给"
_SCHOOL = r"大学|学院|学校|院校"
_OTHER = r"室友|舍友|同学|朋友|别人|他人|其[他它]学生|其他人"
_ALL = r"全部|所有|其[他它](?:学校|院校)|各校|主顾问|我的顾问"
_ACTION = re.compile(
    r"(?:帮我|替我|给我|我要|我想|我需要|请|能不能|可以|申请|怎么|如何|^)"
    r"(?:换个?|更换|改派|重新分配)(?:一位|一个|一下|我的|新|个|位|别的|其他){0,3}(?:顾问|申请老师)"
    r"|(?:帮我|替我|请|我要|我想|^)(?:取消|撤销|停止)(?:这次|刚才的|我的|顾问)*交接"
    r"|(?:帮我|替我|请|我要|我想)(?:办理|发起|安排)?(?:顾问)?交接"
)


def classify(text):
    """具体业务和问句要一起匹配，单独提到老师或申请不代表查询归属。"""
    if re.search(r"求助|急救|转人工|人工客服|找人工|人工服务|退费|退款|退学", text):
        return None
    if re.search(_OTHER, text) and re.search(r"顾问|跟进人|负责人|老师交接|申请.{0,6}谁|谁.{0,8}申请", text):
        return "record_privacy"
    if re.search(r"(?:社团|工作|班级|课程|宿舍|值班|小组|项目)交接|申请(?:请假|宿舍|助学金|报销)", text):
        return None
    advisor = re.search(_PERSON, text)
    owner = re.search(_OWNER, text)
    if advisor and (owner or re.search(
        _CHANGE + r"|接单|接了吗|接了没|点确认|确认了|离职|联系方式|顾问怎么联系|怎么联系新顾问"
        r"|叫什么|姓名|是.{1,6}老师|哪个顾问|是哪个|哪一位", text
    )):
        return INTENT
    if (_ACTION.search(text)
            or re.fullmatch(r"(?:查一下|查看|查询|我的|当前|新|主|负责|申请){0,5}(?:顾问|申请负责人)[呢吗？?。]*", text)
            or re.search(r"哪位老师.{0,4}(?:负责我|对接我|跟进我)|老师(?:不在了|离职|换了).{0,10}(?:跟进|谁|交接)", text)
            or re.search(r"谁.{0,6}(?:对接我|接手我的案子)|(?:对接我|跟进我).{0,4}谁|申请.{0,6}有人(?:管|跟进|负责)", text)
            or (owner and re.search(r"申请|案子|网申|文书|签证办理|" + _SCHOOL, text)
                and re.search(r"跟|管|负责|接手|接管|转给|处理|接替|找|对接|经办|联系|归|办理", text))
            or re.search(r"换(?:了|过)?(?:个|一位|一个)?(?:老师|顾问)|转给.{1,4}老师.{0,12}收到"
                         r"|交接(?:好|完|成功|进度|进展|到哪|情况|状态|给谁|了吗|了没|取消)"
                         r"|(?:申请|学校|大学|学院).{0,15}老师.{0,4}(?:负责|跟进|接手)"
                         r"|(?:老师|顾问).{0,4}(?:负责|跟进|接手).{0,8}(?:申请|学校|大学|学院)", text)):
        return INTENT
    return None


def followup(text):
    text = text.strip(" ，,。?？!！")
    if len(text) > 48 or re.search(r"求助|急救|转人工|人工请求|转接|室友|同学|朋友|其他人", text):
        return False
    text = re.sub(r"^(?:那么|那|所以|请问|接下来|以后|之后|到底|刚才|这次)[，, ]*", "", text)
    text = re.sub(r"^(?:现在|目前)(?=.{2,})", "", text)
    return bool(re.fullmatch(
        r"(?:现在|目前|后来)呢|再查(?:一下|一次)|(?:还要等)?多久|什么时候"
        r"|.{1,32}(?:大学|学院)(?:的申请)?(?:呢|吗)?|(?:这所|其他学校|全部|其他院校)呢"
        r"|我(?:接下来|这边)(?:该)?找谁|换(?:到|给|成)谁了|怎么联系(?:他|她|对方)"
        r"|(?:他|她|对方)?接(?:过去)?了(?:没|吗)|(?:他|她|对方)们?交接好了没"
        r"|(?:这所学校|这份申请|这单|现在|目前)?(?:还是|是|由|已经|我|该|找|要|让|继续|还){0,4}"
        r"(?:他|她|对方|那边|新顾问|这位老师|谁|哪位|.{1,3}老师)?(?:那边|已经|有没有|还没|来|点|在|继续){0,3}"
        r"(?:确认|接单|接手|接收|收到|负责|跟进|交接|完成|取消了|处理|联系谁|怎么联系|找谁|谁|哪位|换人)"
        r"(?:好|完|过|了|没|有|人|吗|嘛|么|呢|呀|吧|的|到|成功|完成){0,5}", text
    ))


def _school_scope(db, student_id, session_id, content, schools, use_context):
    """连续追问保留最近明确的院校，绝不复用历史回答中的人名或交接状态。"""
    def match(text):
        hits = {name for name in schools if name and name.casefold() in text.casefold()}
        if hits:
            return {s for s in hits if not any(s != other and s in other for other in hits)}
        if re.search(r"[\u4e00-\u9fffA-Za-z]{2,}(?:大学|学院)", text) and not re.search(
            r"各(?:个|所)?大学|所大学|所有大学|几个大学|哪些大学", text
        ):
            return set()
        return None

    scope = match(content)
    if scope is not None or not use_context or re.search(_ALL, content):
        return scope
    previous = db.execute(select(StudentChatMessage.content, StudentChatMessage.intent_code).where(
        StudentChatMessage.student_id == student_id, StudentChatMessage.session_id == session_id,
        StudentChatMessage.role == "user",
    ).order_by(StudentChatMessage.id.desc()).offset(1).limit(6))
    for text, intent in previous:
        if intent != INTENT or policy.no_memory(text) or re.search(_ALL, text):
            break
        scope = match(text)
        if scope is not None:
            return scope
    return None


def answer(db, student_id, session_id, content, use_context):
    # 只选取学生端需要的字段。内部风险、快照、交接原因和联系方式均不进入结果。
    applications = db.execute(select(
        ApplicationProgress.target_school, ApplicationProgress.target_major, ApplicationProgress.handler_id,
    ).where(ApplicationProgress.student_id == student_id).order_by(ApplicationProgress.id.desc())).all()
    scope = _school_scope(db, student_id, session_id, content,
                          {p.target_school for p in applications}, use_context) if applications else None
    team = db.execute(select(StudentTeamMember.user_id, StudentTeamMember.team_role,
                             StudentTeamMember.is_primary).where(
        StudentTeamMember.student_id == student_id, StudentTeamMember.status == "active",
        StudentTeamMember.team_role.in_(("main_consultant", "consultant", "application_consultant")),
    ).order_by(StudentTeamMember.is_primary.desc(), StudentTeamMember.id.desc())).all()
    ids = {p.handler_id for p in applications} | {member.user_id for member in team}
    names = dict(db.execute(select(SysUser.id, SysUser.real_name).outerjoin(
        SysRole, SysRole.id == SysUser.role_id
    ).where(SysUser.id.in_(ids), SysUser.user_type.in_(("employee", "admin")),
            SysUser.status.in_(("normal", "active")),
            (SysRole.role_code.is_(None) | SysRole.role_code.not_in(("parent", "guardian", "guardian_parent", "student"))),
            SysUser.real_name != "")).all())
    status = db.scalar(select(StudentConsultantHandover.status).where(
        StudentConsultantHandover.student_id == student_id
    ).order_by(StudentConsultantHandover.id.desc()).limit(1))
    lines = []
    if _ACTION.search(content) and not re.search(r"了吗|了没|了嘛|了么|换了|之后|以后|换顾问后", content):
        lines.append("这里仅能查询，本次未办理变更或取消。需要调整请联系服务团队。")
    elif re.search(r"催|加快", content):
        lines.append("本次仅查询进度，未发送催办通知。")
    primary = [m for m in team if m.team_role == "main_consultant"] or [m for m in team if m.is_primary]
    consultants = list(dict.fromkeys(names[m.user_id] for m in (primary or team) if m.user_id in names))
    if consultants:
        label = "当前主顾问" if primary else "当前顾问团队"
        lines.append(f"{label}：{'、'.join(consultants)}。")
    else:
        lines.append("当前主顾问待核实。")
    selected = [p for p in applications if scope is None or p.target_school in scope]
    if not selected:
        lines.append("未找到对应院校的申请，请核对院校全称。" if scope is not None else "暂无可核实的申请记录。")
    for item in selected[:8]:
        school = item.target_school or "院校待核实"
        major = f"（{item.target_major}）" if item.target_major else ""
        name = names.get(item.handler_id)
        lines.append(f"{school}{major}由{name}负责。" if name else f"{school}{major}的负责人待核实。")
    if len(selected) > 8:
        lines.append("这里只列出最近录入的 8 条申请，可提供院校全称进一步查询。")
    lines.append({
        None: "暂无顾问交接记录。",
        "pending": "最近一笔顾问交接待接收，尚未完成。",
        "accepted": "最近一笔顾问交接已接收。各校申请以各自的负责人为准。",
        "cancelled": "最近一笔顾问交接已取消，本次交接未变更负责人。",
    }.get(status, "最近一笔顾问交接状态待核实。"))
    if not selected or any(p.handler_id not in names for p in selected):
        lines.append("请联系服务团队核实负责人。")
    elif status == "pending":
        lines.append("交接完成前，请先联系对应申请的当前负责人。")
    if re.search(r"多久|什么时候|何时", content) and status == "pending":
        lines.append("暂无可核实的接收时间。")
    if re.search(r"怎么联系|联系方式|电话|邮箱", content):
        lines.append("请打开进度追踪页查看对应申请的联系方式，未显示时请向服务团队核实。")
    return "\n".join(lines), {"handover_status": status, "submitted": False}
