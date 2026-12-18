from gdo.base.Application import Application
from gdo.core.GDT_UInt import GDT_UInt
from gdo.doorbell.GDO_Doorbell_Ring import GDO_Doorbell_Ring as Ring
from gdo.doorbell.method.reply import reply


class announce(reply):
    def gdo_parameters(self):
        return [GDT_UInt('ring').min(1).not_null().positional()]

    def gdo_execute(self):
        if not Application.IS_DOG or not self.allows_connector() or (
                self._env_channel is not None and not self.gdo_in_channels()):
            return self.err('err_method_connector_not_supported')
        if not self.gdo_module().studio_open():
            return self.err('err_doorbell_announce')
        from gdo.audio.method.ipc_say import ipc_say
        from gdo.audio.PlaybackTasks import PlaybackTasks
        from gdo.mira.module_mira import module_mira
        guest = Ring.take_announcement(self.param_value('ring'))
        if not guest:
            return self.err('err_doorbell_announce')
        lang = 'de' if module_mira.microphone_language() == 'de' else 'en'
        name, message = guest['ring_name'], ' '.join(guest['ring_message'].split())
        text = (f'Es klingelt! {name} sagt: {message}' if lang == 'de'
                else f'Ding dong! {name} says: {message}')
        speech = ipc_say().input('text', text).input('lang', lang)
        PlaybackTasks.start(speech.play(), speech=True)
        return self.reply('msg_doorbell_queued')
