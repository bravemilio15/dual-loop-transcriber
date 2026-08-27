/**
 * Gestor de Dispositivos de Audio (Micrófono y Loopback PC).
 */
(function() {
    let deviceCache = { inputs: [], loopbacks: [] };

    async function fetchDevices() {
        try {
            const res = await fetch("/api/devices");
            if (!res.ok) return null;
            deviceCache = await res.json();
            return deviceCache;
        } catch (err) {
            console.error("Error al obtener dispositivos:", err);
            return null;
        }
    }

    async function selectDevices(micId, loopbackId) {
        try {
            const res = await fetch("/api/devices/select", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ mic_id: micId, loopback_id: loopbackId })
            });
            return res.ok;
        } catch (err) {
            console.error("Error al aplicar dispositivos:", err);
            return false;
        }
    }

    async function setVADThreshold(threshold) {
        try {
            const res = await fetch("/api/vad/threshold", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ threshold: parseFloat(threshold) })
            });
            return res.ok;
        } catch (err) {
            console.error("Error al ajustar umbral VAD:", err);
            return false;
        }
    }

    async function setMute(channel, muted) {
        try {
            const res = await fetch("/api/devices/mute", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ channel: channel, muted: Boolean(muted) })
            });
            return res.ok;
        } catch (err) {
            console.error("Error al enviar comando mute:", err);
            return false;
        }
    }

    window.DLT_Devices = {
        fetch: fetchDevices,
        select: selectDevices,
        setVADThreshold: setVADThreshold,
        setMute: setMute,
        getCache: () => deviceCache
    };
})();
