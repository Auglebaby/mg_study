from app.core.config import settings
from app.core.security import digest

IDENTITY = """
SELECT u.id AS user_id,u.real_name,r.role_code,i.id AS student_id,u.phone{extra}
FROM sys_user u JOIN sys_role r ON r.id=u.role_id AND r.status=1
LEFT JOIN student_info i ON i.user_id=u.id
"""
ACTIVE = " u.status='normal' AND (r.role_code!='student' OR i.status='active') "


def find_account(db, *, phone=None, username=None):
    key, value = ("phone", phone) if phone else ("username", username)
    db.execute(
        IDENTITY.format(extra=",u.password_hash")
        + f"WHERE {ACTIVE} AND u.{key}=%s LIMIT 2",
        (value,),
    )
    rows = db.fetchall()
    return rows[0] if len(rows) == 1 else None


def session_user(db, token):
    if not token:
        return None
    db.execute(
        IDENTITY.format(extra="")
        + """
        JOIN sys_auth_session s ON s.user_id=u.id AND s.role_code=r.role_code
        WHERE s.session_token=%s AND s.expire_time>NOW() AND s.revoked=0 AND """
        + ACTIVE,
        (digest(token),),
    )
    return db.fetchone()


def save_session(db, token, user, channel):
    db.execute(
        """INSERT INTO sys_auth_session
        (session_token,user_id,role_code,login_channel,expire_time)
        VALUES (%s,%s,%s,%s,NOW()+INTERVAL %s HOUR)""",
        (
            digest(token),
            user["user_id"],
            user["role_code"],
            channel,
            settings.session_hours,
        ),
    )


def save_code(db, phone, code):
    db.execute(
        """INSERT INTO sys_auth_sms_code (phone,code,expire_time)
        VALUES (%s,%s,NOW()+INTERVAL 5 MINUTE)""",
        (phone, digest(code)),
    )


def consume_code(db, phone, code):
    db.execute(
        """SELECT id FROM sys_auth_sms_code WHERE phone=%s AND scene='login'
                 ORDER BY id DESC LIMIT 1 FOR UPDATE""",
        (phone,),
    )
    row = db.fetchone()
    if not row:
        return False
    return (
        db.execute(
            """UPDATE sys_auth_sms_code SET used=1 WHERE id=%s AND code=%s
                       AND used=0 AND expire_time>NOW()""",
            (row["id"], digest(code)),
        )
        == 1
    )
