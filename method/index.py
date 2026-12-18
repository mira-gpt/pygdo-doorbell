import hmac
import secrets
import time
from html import escape

from gdo.base.Application import Application
from gdo.base.DBLock import DBLock
from gdo.base.Method import Method
from gdo.base.Trans import t
from gdo.core.GDT_Serialize import GDT_Serialize
from gdo.core.GDT_TemplateHTML import GDT_TemplateHTML
from gdo.doorbell.GDO_Doorbell_Ring import GDO_Doorbell_Ring as Ring
from gdo.message.GDT_HTML import GDT_HTML


class index(Method):
    TOKEN = 'doorbell_token'

    @staticmethod
    def consent(token):
        # A query parameter alone must not opt in an unchecked form.
        return hmac.digest(token.encode(), b'public-announcement', 'sha256').hex()

    def gdo_connectors(self):
        return 'web'

    def gdo_session_lock(self):
        # Serialize admission across web workers until the session has been saved.
        if Application.get_request_method() == 'POST' and self._env_session.is_persisted():
            return DBLock('doorbell:admission')

    def gdo_execute(self):
        Application.header('Cache-Control', 'private, no-store')
        session = Application.get_session()
        post = Application.get_request_method() == 'POST'
        if not session.is_persisted():
            return GDT_HTML().html(f'<a href="{escape(self.href())}">{t("doorbell_cookie")}</a>')
        if post:
            # The request may have loaded the session before a concurrent POST finished.
            row = session.table().select('sess_data').where(
                f'sess_id={int(session.get_id())}').nocache().exec().fetch_assoc()
            if not row:
                return self.err('err_csrf')
            latest = GDT_Serialize('sess_data').to_value(row['sess_data']) or {}
            for key in (self.TOKEN, Ring.SESSION_KEY):
                if key in latest:
                    session.set(key, latest[key])
                else:
                    session.remove(key)
        if visit := Ring.status(session):
            return self.status_page(visit)
        module = self.gdo_module()
        if not module.studio_open():
            return GDT_HTML().text(t('doorbell_offline'))
        if post:
            return self.submit(session)
        token, issued = session.get(self.TOKEN, ('', 0))
        minutes = Ring.access_minutes()
        if not token or time.time() - issued >= 60 * minutes:
            token = secrets.token_hex(24)
            session.set(self.TOKEN, [token, time.time()])
        days = module.get_config_value('doorbell_retention_days')
        policy = t('doorbell_days', (days,)) if days else t('doorbell_manual')
        return GDT_TemplateHTML('doorbell', 'ring.html', dict(
            action=escape(self.href()), token=token, policy=policy,
            consent=self.consent(token), announce=t('doorbell_announce'),
            name=t('doorbell_name'), message=t('doorbell_message'),
            submit=t('doorbell_submit'), intro=t('doorbell_intro', (minutes,))))

    def submit(self, session):
        def field(key):
            value = self._raw_args.get_val(key)
            if isinstance(value, list) and len(value) == 1:
                value = value[0]
            return value.strip() if isinstance(value, str) else ''

        token, issued = session.get(self.TOKEN, ('', 0))
        if (not token or time.time() - issued >= 60 * Ring.access_minutes() or
                not secrets.compare_digest(token.encode(), field('doorbell_token').encode())):
            return self.err('err_csrf')
        name, message = field('ring_name'), field('ring_message')
        if not 1 <= len(name) <= 32 or not 1 <= len(message) <= 240 or not name.isprintable():
            return self.err('err_doorbell_input')
        if Ring.busy():
            return self.err('err_doorbell_busy')
        session.remove(self.TOKEN)
        public = secrets.compare_digest(field('ring_public').encode(), self.consent(token).encode())
        Ring.create_for_session(session, name, message, public=public)
        return self.status_page({'status': 'pending'})

    @staticmethod
    def status_page(visit):
        state = visit['status']
        return GDT_TemplateHTML('doorbell', 'status.html', dict(
            state=state, label=t('doorbell_' + state), reply=escape(visit.get('reply', '')),
            answered=escape(t('doorbell_answered')), missed=escape(t('doorbell_missed')),
            expired=escape(t('doorbell_expired'))))
