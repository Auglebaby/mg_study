"""企微回调仅验签、解析和去重。业务在空回执发出后执行。"""

from collections import OrderedDict
from threading import Lock
from time import monotonic
from xml.etree import ElementTree as ET

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import PlainTextResponse

from app.adapters import wecom
from app.core.config import settings
from app.services.wecom import handle_text

router = APIRouter(prefix="/wecom", tags=["企业微信"])
_seen = OrderedDict()
_lock = Lock()


def _duplicate(msg_id):
    with _lock:
        now = monotonic()
        expires = _seen.pop(msg_id, 0)
        _seen[msg_id] = expires if expires > now else now + 300
        if len(_seen) > 4096:
            _seen.popitem(last=False)
        return expires > now


class _MessageTree(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError("企微回调不允许 DTD")


def _xml(data):
    return ET.fromstring(data, parser=ET.XMLParser(target=_MessageTree()))


def _decrypt(request, encrypted):
    params = request.query_params
    if not settings.wecom_enabled or not wecom.verify_signature(
        params.get("msg_signature"),
        params.get("timestamp"),
        params.get("nonce"),
        encrypted,
    ):
        raise HTTPException(403, "企微回调未启用或签名无效")
    try:
        return wecom.decrypt(encrypted)
    except ValueError:
        raise HTTPException(403, "企微回调解密失败") from None


@router.get("/mode")
def mode():
    return {"enabled": settings.wecom_enabled, "configured": wecom.configured()}


@router.get("/callback", response_class=PlainTextResponse)
def verify(request: Request, echostr: str = ""):
    return _decrypt(request, echostr)


@router.post("/callback", response_class=PlainTextResponse)
async def callback(request: Request, background: BackgroundTasks):
    try:
        envelope = _xml((await request.body()).decode())
        message = _xml(_decrypt(request, envelope.findtext("Encrypt")))
    except (ValueError, ET.ParseError):
        raise HTTPException(403, "企微回调格式错误") from None
    kind = message.findtext("MsgType")
    agent = message.findtext("AgentID")
    if (kind == "text" or agent is not None) and agent != str(settings.wecom_agent_id):
        raise HTTPException(403, "企微应用不匹配")
    if kind == "text":
        sender = message.findtext("FromUserName")
        msg_id = message.findtext("MsgId")
        content = message.findtext("Content", "").strip()
        if not sender or not msg_id or not content:
            raise HTTPException(403, "企微文本消息不完整")
        if not _duplicate(msg_id):
            background.add_task(handle_text, sender, content)
    return ""
