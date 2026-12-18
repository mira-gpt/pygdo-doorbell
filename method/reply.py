from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_UInt import GDT_UInt
from gdo.doorbell.GDO_Doorbell_Ring import GDO_Doorbell_Ring


class reply(Method):
    def gdo_connectors(self):
        return 'tcp'

    def gdo_user_permission(self):
        return 'owner'

    def gdo_needs_authentication(self):
        return True

    def gdo_in_channels(self):
        msg = getattr(self, '_message', None)
        origin = getattr(msg, '_tcp_origin', None)
        return bool(origin is not None and self._env_channel is not None
                    and msg._origin_authenticated is True
                    and origin.channel is self._env_channel
                    and origin.session is self._env_session
                    and origin.connector is self._env_server.get_connector())

    def gdo_parameters(self):
        return [GDT_UInt('ring').min(1).positional(),
                GDT_String('text').maxlen(480).not_null().positional()]

    def gdo_execute(self):
        if not Application.IS_DOG or not self.allows_connector() or (
                self._env_channel is not None and not self.gdo_in_channels()):
            return self.err('err_method_connector_not_supported')
        if not GDO_Doorbell_Ring.answer(self.param_value('ring'), self.param_val('text')):
            return self.err('err_doorbell_closed')
        return self.reply('msg_doorbell_saved')
