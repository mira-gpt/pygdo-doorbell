from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.base.ModuleLoader import ModuleLoader
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_UInt import GDT_UInt
from gdo.doorbell.GDO_Doorbell_Ring import GDO_Doorbell_Ring


class ipc_ring(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_parameters(self):
        return [GDT_UInt('ring').min(1).positional(), GDT_Bool('public').initial('0').positional()]

    def gdo_execute(self):
        if not Application.IS_DOG or not self._env_user or not self._env_user.is_system():
            return self.empty()
        mira = ModuleLoader.instance().get_module('mira')
        if mira and mira.is_enabled() and mira.cfg_agent_name() == 'mira':
            from gdo.mira.util import send_to_mira
            rid = self.param_value('ring')
            if event := GDO_Doorbell_Ring.claim_event(rid):
                live = mira.cfg_mira_livemode() in ('show', 'stream')
                public = live and self.param_value('public') is True
                if live:
                    flags = ' --live=show' + (' --public-announce=1' if public else '')
                    event = event.replace('\n', flags + '\n', 1)
                if Application.db().is_in_transaction():
                    if public:
                        Application.defer_after_commit(GDO_Doorbell_Ring.allow_announcement, rid)
                    Application.defer_after_commit(send_to_mira, event, interrupt=False)
                else:
                    if public:
                        GDO_Doorbell_Ring.allow_announcement(rid)
                    send_to_mira(event, interrupt=False)
        return self.empty()
