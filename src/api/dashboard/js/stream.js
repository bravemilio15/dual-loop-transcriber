/**
 * Gestor del Flujo de Transcripción Principal (Smart Paragraph Merging, Mute Toggles & Studio Controls).
 */
(function() {
    const streamCanvas = document.getElementById("stream-canvas");
    const emptyState = document.getElementById("empty-state");
    const vramVal = document.getElementById("vram-val");
    const pCountVal = document.getElementById("p-count-val");
    const autoscrollBtn = document.getElementById("autoscroll-btn");
    const autoscrollText = document.getElementById("autoscroll-text");
    const clearBtn = document.getElementById("clear-btn");
    const copyAllBtn = document.getElementById("copy-all-btn");
    const searchInput = document.getElementById("search-input");
    const sessionClock = document.getElementById("session-clock");
    const testModeBtn = document.getElementById("test-mode-btn");
    const testBtnText = document.getElementById("test-btn-text");
    const modeStatusPill = document.getElementById("mode-status-pill");
    const modeStatusText = document.getElementById("mode-status-text");
    const micMuteBtn = document.getElementById("mic-mute-btn");
    const loopMuteBtn = document.getElementById("loop-mute-btn");
    const micFill = document.getElementById("mic-fill");
    const loopFill = document.getElementById("loop-fill");
    const micStatusBadge = document.getElementById("mic-status-badge");
    const loopStatusBadge = document.getElementById("loop-status-badge");
    const toastFloat = document.getElementById("toast-float");
    const toastMsg = document.getElementById("toast-msg");

    let autoScroll = true;
    let paragraphCount = 0;
    let isTestMode = false;
    let isMicMuted = false;
    let isLoopMuted = false;

    let currentParagraphCard = null;
    let lastTimestampMs = 0;
    const MERGE_WINDOW_MS = 12000;  // 12 segundos para fusionar ideas completas en un solo párrafo
    const MAX_PARAGRAPH_CHARS = 950; // Hasta ~150 palabras por bloque temático

    if (sessionClock) {
        sessionClock.textContent = "Sesión: " + new Date().toLocaleTimeString();
    }

    function triggerToast(msg) {
        if (!toastFloat || !toastMsg) return;
        toastMsg.textContent = msg;
        toastFloat.classList.add("show");
        setTimeout(() => { toastFloat.classList.remove("show"); }, 2400);
    }

    function updateModePresentation(testing) {
        if (!modeStatusPill || !modeStatusText || !testModeBtn || !testBtnText) return;
        if (testing) {
            modeStatusPill.className = "status-pill test";
            modeStatusText.textContent = "Modo Prueba";
            testModeBtn.classList.add("active");
            testBtnText.textContent = "Salir de Prueba";
        } else {
            modeStatusPill.className = "status-pill live";
            modeStatusText.textContent = "Sesión en Vivo";
            testModeBtn.classList.remove("active");
            testBtnText.textContent = "Modo Prueba";
        }
    }

    if (testModeBtn) {
        testModeBtn.addEventListener("click", async () => {
            isTestMode = !isTestMode;
            const newMode = isTestMode ? "test" : "live";
            try {
                const res = await fetch("/api/mode", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ mode: newMode })
                });
                if (res.ok) {
                    currentParagraphCard = null;
                    updateModePresentation(isTestMode);
                    triggerToast(isTestMode ? "Modo Prueba activo (efímero, sin guardado)" : "Sesión en Vivo activa (guardando en .md)");
                }
            } catch (err) {
                triggerToast("Error de conexión al cambiar modo");
            }
        });
    }

    // Controles de Mute / Unmute interactivos en los medidores
    if (micMuteBtn) {
        micMuteBtn.addEventListener("click", async () => {
            isMicMuted = !isMicMuted;
            micMuteBtn.classList.toggle("muted", isMicMuted);
            if (window.DLT_Devices) {
                await window.DLT_Devices.setMute("mic", isMicMuted);
            }
            triggerToast(isMicMuted ? "Micrófono Silenciado" : "Micrófono Reactivado");
        });
    }

    if (loopMuteBtn) {
        loopMuteBtn.addEventListener("click", async () => {
            isLoopMuted = !isLoopMuted;
            loopMuteBtn.classList.toggle("muted", isLoopMuted);
            if (window.DLT_Devices) {
                await window.DLT_Devices.setMute("loopback", isLoopMuted);
            }
            triggerToast(isLoopMuted ? "Audio PC Silenciado" : "Audio PC Reactivado");
        });
    }

    if (autoscrollBtn) {
        autoscrollBtn.addEventListener("click", () => {
            autoScroll = !autoScroll;
            autoscrollBtn.classList.toggle("primary", autoScroll);
            if (autoscrollText) {
                autoscrollText.textContent = "Auto-Scroll: " + (autoScroll ? "On" : "Off");
            }
        });
    }

    if (clearBtn) {
        clearBtn.addEventListener("click", () => {
            if (!streamCanvas) return;
            streamCanvas.innerHTML = "";
            paragraphCount = 0;
            currentParagraphCard = null;
            if (pCountVal) pCountVal.textContent = "0";
            if (emptyState) {
                streamCanvas.appendChild(emptyState);
                emptyState.style.display = "flex";
            }
        });
    }

    if (copyAllBtn) {
        copyAllBtn.addEventListener("click", () => {
            if (!streamCanvas) return;
            const texts = streamCanvas.querySelectorAll(".card-text");
            const full = Array.from(texts).map(t => t.textContent.trim()).filter(Boolean).join("\n\n");
            if (full) {
                navigator.clipboard.writeText(full);
                triggerToast("Toda la sesión copiada al portapapeles");
            } else {
                triggerToast("No hay texto para copiar");
            }
        });
    }

    if (searchInput) {
        searchInput.addEventListener("input", (e) => {
            if (!streamCanvas) return;
            const term = e.target.value.toLowerCase().trim();
            const cards = streamCanvas.querySelectorAll(".paragraph-card");
            cards.forEach(card => {
                const textEl = card.querySelector(".card-text");
                const text = textEl ? textEl.textContent.toLowerCase() : "";
                card.style.display = text.includes(term) ? "flex" : "none";
            });
        });
    }

    // Fusión Continua y Párrafos Completos con Soporte de Locutores
    function appendStreamChunk(timestamp, rawText, speaker) {
        if (!streamCanvas) return;
        const clean = (rawText || "").trim();
        if (!clean) return;
        const cleanSpeaker = (speaker || "").trim();

        if (emptyState && emptyState.parentNode) {
            emptyState.style.display = "none";
        }

        const now = Date.now();
        const delta = now - lastTimestampMs;
        lastTimestampMs = now;

        // Si la tarjeta previa sigue en la ventana de 12 segundos, es del MISMO locutor y no supera 950 caracteres, se une
        if (
            currentParagraphCard &&
            currentParagraphCard.speaker === cleanSpeaker &&
            delta <= MERGE_WINDOW_MS &&
            currentParagraphCard.textEl.textContent.length < MAX_PARAGRAPH_CHARS
        ) {
            const current = currentParagraphCard.textEl.textContent.trim();
            const joiner = (/[.!?]$/.test(current) || /^¡|^¿/.test(clean)) ? " " : " ";

            const span = document.createElement("span");
            span.className = "token-append";
            span.textContent = joiner + clean;

            currentParagraphCard.textEl.appendChild(span);
            if (currentParagraphCard.timeBadge) {
                currentParagraphCard.timeBadge.textContent = timestamp;
            }
        } else {
            // Nuevo Párrafo Apple Card
            const card = document.createElement("div");
            card.className = "paragraph-card";

            const meta = document.createElement("div");
            meta.className = "card-meta";

            const metaLeft = document.createElement("div");
            metaLeft.style.display = "flex";
            metaLeft.style.alignItems = "center";

            const timeBadge = document.createElement("span");
            timeBadge.className = "meta-timestamp";
            timeBadge.textContent = timestamp;
            metaLeft.appendChild(timeBadge);

            if (cleanSpeaker) {
                const speakerBadge = document.createElement("span");
                speakerBadge.className = "meta-speaker-badge";
                speakerBadge.textContent = cleanSpeaker;
                metaLeft.appendChild(speakerBadge);
            }

            const copyBtn = document.createElement("button");
            copyBtn.className = "card-copy-btn";
            copyBtn.innerHTML = '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg> Copiar';

            const textEl = document.createElement("div");
            textEl.className = "card-text";
            textEl.textContent = clean;

            copyBtn.onclick = () => {
                const spkPrefix = cleanSpeaker ? `[${cleanSpeaker}] ` : "";
                navigator.clipboard.writeText(spkPrefix + textEl.textContent.trim());
                triggerToast("Párrafo copiado");
            };

            meta.appendChild(metaLeft);
            meta.appendChild(copyBtn);

            card.appendChild(meta);
            card.appendChild(textEl);

            streamCanvas.appendChild(card);
            paragraphCount++;
            if (pCountVal) pCountVal.textContent = paragraphCount;

            currentParagraphCard = {
                cardEl: card,
                textEl: textEl,
                timeBadge: timeBadge,
                speaker: cleanSpeaker
            };
        }

        if (autoScroll) {
            streamCanvas.scrollTop = streamCanvas.scrollHeight;
        }
    }

    function setCapsuleState(badge, state) {
        if (!badge) return;
        badge.className = "status-glow-badge";
        if (state === "muted") {
            badge.classList.add("error");
            badge.textContent = "Silenciado";
        } else if (state === "ok") {
            badge.classList.add("ok");
            badge.textContent = "Activo";
        } else if (state === "warn") {
            badge.classList.add("warn");
            badge.textContent = "Silencio";
        } else {
            badge.classList.add("error");
            badge.textContent = "Inactivo";
        }
    }

    // Suscripción al bus WebSocket
    if (window.DLT_WS) {
        window.DLT_WS.on("transcript", (data) => {
            if (data) {
                appendStreamChunk(data.timestamp, data.text, data.speaker);
            }
        });

        window.DLT_WS.on("test_transcript", (data) => {
            if (data) {
                appendStreamChunk(data.timestamp, data.text, data.speaker);
            }
        });

        window.DLT_WS.on("vram", (data) => {
            if (vramVal) vramVal.textContent = data.used_mb + " MB";
        });

        window.DLT_WS.on("audio_levels", (data) => {
            if (micFill) {
                const micPct = Math.min(Math.round((data.mic_level || 0) * 100), 100);
                micFill.style.width = (data.is_mic_muted ? 0 : micPct) + "%";
            }
            if (micStatusBadge) {
                setCapsuleState(micStatusBadge, data.is_mic_muted ? "muted" : data.mic_status);
            }
            if (micMuteBtn) {
                micMuteBtn.classList.toggle("muted", Boolean(data.is_mic_muted));
            }

            if (loopFill) {
                const loopPct = Math.min(Math.round((data.loopback_level || 0) * 100), 100);
                loopFill.style.width = (data.is_loop_muted ? 0 : loopPct) + "%";
            }
            if (loopStatusBadge) {
                setCapsuleState(loopStatusBadge, data.is_loop_muted ? "muted" : data.loopback_status);
            }
            if (loopMuteBtn) {
                loopMuteBtn.classList.toggle("muted", Boolean(data.is_loop_muted));
            }
        });
    }

    window.DLT_Stream = {
        appendChunk: appendStreamChunk,
        triggerToast: triggerToast,
        setMode: updateModePresentation
    };
})();
