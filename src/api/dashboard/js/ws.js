/**
 * Cliente WebSocket desacoplado con soporte de reconexión y bus de eventos.
 */
(function() {
    let socket = null;
    const listeners = {
        transcript: [],
        test_transcript: [],
        vram: [],
        audio_levels: [],
        open: [],
        close: []
    };

    function on(eventType, callback) {
        if (listeners[eventType]) {
            listeners[eventType].push(callback);
        }
    }

    function emit(eventType, data) {
        if (listeners[eventType]) {
            listeners[eventType].forEach(cb => {
                try {
                    cb(data);
                } catch (e) {
                    console.error("Error en callback WS:", e);
                }
            });
        }
    }

    function initWebSocket() {
        const loc = window.location;
        const proto = loc.protocol === "https:" ? "wss:" : "ws:";
        const wsUrl = proto + "//" + loc.host + "/ws";

        socket = new WebSocket(wsUrl);

        socket.onopen = () => {
            emit("open", null);
        };

        socket.onmessage = (event) => {
            try {
                const msg = JSON.parse(event.data);
                if (msg.type && listeners[msg.type]) {
                    emit(msg.type, msg.data);
                }
            } catch (err) {}
        };

        socket.onclose = () => {
            emit("close", null);
            setTimeout(initWebSocket, 2000);
        };

        socket.onerror = () => {
            try {
                socket.close();
            } catch (e) {}
        };
    }

    window.DLT_WS = {
        init: initWebSocket,
        on: on
    };

    // Auto-iniciar al cargar el script
    initWebSocket();
})();
