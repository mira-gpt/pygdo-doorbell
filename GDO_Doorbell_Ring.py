import json
import time

from gdo.base.Application import Application
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.base.IPC import IPC
from gdo.base.Query import Type
from gdo.core.GDT_AutoInc import GDT_AutoInc
from gdo.core.GDT_String import GDT_String
from gdo.date.GDT_Timestamp import GDT_Timestamp
from gdo.date.Time import Time


class GDO_Doorbell_Ring(GDO):
    @staticmethod
    def access_minutes():
        from gdo.doorbell import module_doorbell
        return module_doorbell.instance().get_config_value('doorbell_access_minutes')

    @classmethod
    def wait_seconds(cls):
        from gdo.doorbell import module_doorbell
        wait = module_doorbell.instance().get_config_value('doorbell_wait_minutes')
        return 60 * min(wait, cls.access_minutes())

    SESSION_KEY = 'doorbell_visit'
    # Dog-only, short-lived opt-ins. Restarting Dog drops them, never restores them.
    _announcements = {}

    @classmethod
    def allow_announcement(cls, rid):
        now = time.monotonic()
        cls._announcements = {k: v for k, v in cls._announcements.items() if v > now}
        cls._announcements[int(rid)] = now + cls.wait_seconds()

    @classmethod
    def take_announcement(cls, rid):
        rid = int(rid)
        if cls._announcements.pop(rid, 0) <= time.monotonic():
            return None
        cutoff = GDT.quote(Time.get_date(time.time() - cls.wait_seconds()))
        return cls.table().select('ring_name,ring_message').where(
            f'ring_id={rid} AND ring_claimed IS NOT NULL AND ring_created>{cutoff}'
        ).nocache().exec().fetch_assoc()

    @classmethod
    def cleanup(cls, days):
        if days not in range(1, 8):
            return 0
        cutoff = GDT.quote(Time.get_date(time.time() - days * 86400)[:23])
        return cls.table().delete_where(f'ring_created < {cutoff}')

    @classmethod
    def busy(cls):
        cutoff = GDT.quote(Time.get_date(time.time() - 60)[:23])
        result = cls.table().select('COUNT(*) AS total').where(
            f'ring_created >= {cutoff}').nocache().exec().fetch_assoc()
        return int(result['total']) >= 6

    def gdo_cached(self):
        return False

    def gdo_columns(self):
        return [
            GDT_AutoInc('ring_id'),
            GDT_String('ring_name').maxlen(32).not_null(),
            GDT_String('ring_message').maxlen(240).not_null(),
            GDT_Timestamp('ring_created').not_null(),
            GDT_Timestamp('ring_claimed'),
            GDT_String('ring_reply').maxlen(480),
            GDT_Timestamp('ring_answered'),
        ]

    @classmethod
    def create_for_session(cls, session, name, message, *, public=False):
        """Called only after the web form's CSRF and admission checks."""
        name, message = name.strip(), message.strip()
        if not session.is_persisted() or not 1 <= len(name) <= 32 or not 1 <= len(message) <= 240:
            raise ValueError('Invalid doorbell submission')
        now = time.time()
        # Keep visitor text out of the global object cache.
        insert = cls.table().query().type(Type.INSERT).set_vals(dict(
            ring_name=name, ring_message=message, ring_created=Time.get_date(now)[:23]))
        rid = str(insert.exec().lastrowid)
        # Only the server-side session selects the ring. Never accept a browser ID.
        session.set(cls.SESSION_KEY, [rid, now])
        args = ('doorbell.ipc_ring', [rid, '1'] if public is True else [rid])
        if Application.db().is_in_transaction():
            Application.defer_after_commit(IPC.send_to_dog, *args)
        else:
            IPC.send_to_dog(*args)
        return rid

    @classmethod
    def status(cls, session):
        visit = session.get(cls.SESSION_KEY)
        if not visit:
            return None
        rid, created = visit
        age = time.time() - created
        if age >= 60 * cls.access_minutes():
            session.remove(cls.SESSION_KEY)
            return None
        result = cls.table().select('ring_reply').where(
            f'ring_id={int(rid)} AND ring_created={GDT.quote(Time.get_date(created)[:23])}'
        ).nocache().exec().fetch_assoc()
        if not result:
            return None
        if result['ring_reply'] is not None:
            return dict(status='answered', reply=result['ring_reply'])
        return dict(status='missed' if age >= cls.wait_seconds() else 'pending')

    @classmethod
    def _pending_update(cls, rid, values):
        cutoff = GDT.quote(Time.get_date(time.time() - cls.wait_seconds()))
        return cls.table().query().type(Type.UPDATE).set_vals(values).where(
            f'ring_id={int(rid)} AND ring_answered IS NULL AND ring_created>{cutoff}')

    @classmethod
    def answer(cls, rid, text):
        text = text.strip()
        if not 1 <= len(text) <= 480:
            return False
        return cls._pending_update(rid, dict(
            ring_reply=text, ring_answered=Time.get_date(time.time())
        )).exec().rowcount == 1

    @classmethod
    def claim_event(cls, rid):
        rid = int(rid)
        claim = cls._pending_update(rid, dict(ring_claimed=Time.get_date(time.time())))
        if claim.where('ring_claimed IS NULL').exec().rowcount != 1:
            return None
        row = cls.table().select('ring_name,ring_message').where(
            f'ring_id={rid}').nocache().exec().fetch_assoc()
        if row:
            # One JSON line: guest text cannot add another event header or terminator.
            payload = json.dumps(dict(row), ensure_ascii=True).replace('$', r'\u0024')
            return f'$doorbell --ring-id={rid}\n{payload}\n$doorbell_done'
