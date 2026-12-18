from gdo.core.MethodCronjob import MethodCronjob
from gdo.doorbell.GDO_Doorbell_Ring import GDO_Doorbell_Ring


class cleanup(MethodCronjob):
    def gdo_run_at(self):
        return '0 * * * *'

    def gdo_execute(self):
        GDO_Doorbell_Ring.cleanup(self.gdo_module().get_config_value('doorbell_retention_days'))
        return self.empty()
