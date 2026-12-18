"use strict";
window.gdo ??= {};
window.gdo.doorbell = {
    gdo_init() {
        // PyGDO sorts complete module groups after sidebar hooks return.
        const plate = document.querySelector('[data-doorbell-plate]')?.closest('li');
        if (plate) plate.parentElement.prepend(plate);
        const panel = document.querySelector('[data-doorbell]');
        if (!panel) return;
        const heartbeat = window.gdo.heartbeat;
        heartbeat?.subscribe('doorbell', heartbeat.interval(), visit => {
            const state = visit?.status ?? 'expired';
            if (state === 'pending') return;
            panel.dataset.doorbell = state;
            panel.querySelector('strong').textContent = panel.dataset[state];
            panel.querySelector('p').textContent = visit?.reply ?? '';
            if (state === 'expired') heartbeat.topics.delete('doorbell');
        });
    },
};
