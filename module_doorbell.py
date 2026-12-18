from gdo.base.Application import Application
from gdo.base.GDO_Module import GDO_Module
from gdo.base.ModuleLoader import ModuleLoader
from gdo.doorbell.GDO_Doorbell_Ring import GDO_Doorbell_Ring
from gdo.ui.GDT_Link import GDT_Link
from gdo.ui.GDT_Range import GDT_Range


class module_doorbell(GDO_Module):
    def gdo_init_sidebar(self, page):
        plate = (GDT_Link().href(self.href('index')).text('doorbell_plate').icon(None)
                 .attr('data-doorbell-plate', '1').nofollow())
        page._left_bar.add_field(plate)

    def gdo_load_scripts(self, page):
        self.add_css('css/doorbell.css')
        self.add_js('js/doorbell.js')

    @staticmethod
    def studio_open():
        mira = ModuleLoader.instance().get_module('mira')
        return bool(mira and mira.is_enabled() and mira.cfg_agent_name() == 'mira'
                    and mira.cfg_mira_livemode() in ('show', 'stream'))

    def gdo_classes(self):
        return [GDO_Doorbell_Ring]

    def gdo_friendencies(self):
        return ['mira']

    def gdo_subscribe_events(self):
        self.subscribe('web_heartbeat', self.on_web_heartbeat)

    @staticmethod
    async def on_web_heartbeat(user, topics, data):
        if 'doorbell' in topics and Application.has_session():
            data['doorbell'] = GDO_Doorbell_Ring.status(Application.get_session())

    def gdo_dependencies(self) -> list[str]:
        return ['ui']

    def gdo_module_config(self):
        return [
            GDT_Range('doorbell_wait_minutes', 1, 60).initial('5').tooltip('tt_doorbell_wait_minutes'),
            GDT_Range('doorbell_access_minutes', 1, 60).initial('5').tooltip('tt_doorbell_access_minutes'),
            GDT_Range('doorbell_retention_days', 1, 7, unlimited=True)
            .initial('7').tooltip('tt_doorbell_retention_days'),
        ]
