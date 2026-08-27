/**
 * Máquina de Estados del Onboarding (4 Pantallas estilo Apple & Tesla).
 * Incorpora Hysteresis / Peak-Hold y Suavizado Exponencial para eliminar parpadeos.
 */
(function() {
    const overlay = document.getElementById("onboarding-overlay");
    const testDevicesHeaderBtn = document.getElementById("test-devices-header-btn");

    // Indicadores de Paso
    const dot1 = document.getElementById("dot-step-1");
    const dot2 = document.getElementById("dot-step-2");
    const dot3 = document.getElementById("dot-step-3");

    // Vistas de Pasos
    const viewStep1 = document.getElementById("view-step-1");
    const viewStep2 = document.getElementById("view-step-2");
    const viewStep3 = document.getElementById("view-step-3");

    // Elementos Paso 1 (Micrófono)
    const micOrb = document.getElementById("mic-dynamic-orb");
    const micBadgeIcon = document.getElementById("mic-badge-icon");
    const micWaveBars = document.getElementById("mic-wave-bars");
    const micSelect = document.getElementById("setup-mic-select");
    const micSlider = document.getElementById("mic-sensitivity-slider");
    const micSliderVal = document.getElementById("mic-slider-val");
    const micSpeechBox = document.getElementById("mic-speech-box");
    const micNextBtn = document.getElementById("mic-next-btn");

    // Elementos Paso 2 (PC Loopback)
    const loopOrb = document.getElementById("loop-dynamic-orb");
    const loopBadgeIcon = document.getElementById("loop-badge-icon");
    const loopWaveBars = document.getElementById("loop-wave-bars");
    const loopSelect = document.getElementById("setup-loop-select");
    const loopSlider = document.getElementById("loop-sensitivity-slider");
    const loopSliderVal = document.getElementById("loop-slider-val");
    const loopSpeechBox = document.getElementById("loop-speech-box");
    const loopBackBtn = document.getElementById("loop-back-btn");
    const loopNextBtn = document.getElementById("loop-next-btn");

    // Elementos Paso 3 (Confirmación)
    const confirmMicName = document.getElementById("confirm-mic-name");
    const confirmLoopName = document.getElementById("confirm-loop-name");
    const confirmStartBtn = document.getElementById("confirm-start-btn");
    const confirmBackBtn = document.getElementById("confirm-back-btn");

    // Chips de información en Header del Dashboard
    const activeMicName = document.getElementById("active-mic-name");
    const activeLoopName = document.getElementById("active-loop-name");

    let currentStep = 1;
    let selectedMicId = "";
    let selectedMicName = "Predeterminado del Sistema";
    let selectedLoopId = "";
    let selectedLoopName = "Predeterminado del Sistema";
    let currentVADThreshold = 0.15;

    // Estados de Hysteresis / Suavizado para evitar parpadeos
    let micHoldUntil = 0;
    let loopHoldUntil = 0;
    let smoothMicRMS = 0;
    let smoothLoopRMS = 0;

    // SVG Icons para los estados del Orb
    const SVG_X_ICON = '<svg viewBox="0 0 24 24"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>';
    const SVG_SPIN_ICON = '<svg class="badge-spinner" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" stroke-dasharray="32" stroke-dashoffset="12"/></svg>';
    const SVG_CHECK_ICON = '<svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"/></svg>';

    function resetSpeechBoxes() {
        if (micSpeechBox) {
            micSpeechBox.textContent = "Di algo para probar el micrófono en tiempo real...";
            micSpeechBox.classList.remove("has-speech");
        }
        if (loopSpeechBox) {
            loopSpeechBox.textContent = "Reproduce un audio en la PC para comprobar la transcripción...";
            loopSpeechBox.classList.remove("has-speech");
        }
    }

    function setStep(step) {
        currentStep = step;
        resetSpeechBoxes();

        [viewStep1, viewStep2, viewStep3].forEach(v => {
            if (v) v.classList.remove("active");
        });
        [dot1, dot2, dot3].forEach((d, idx) => {
            if (d) {
                d.classList.remove("active", "completed");
                if (idx + 1 === step) d.classList.add("active");
                else if (idx + 1 < step) d.classList.add("completed");
            }
        });

        if (step === 1 && viewStep1) viewStep1.classList.add("active");
        if (step === 2 && viewStep2) viewStep2.classList.add("active");
        if (step === 3 && viewStep3) {
            viewStep3.classList.add("active");
            if (confirmMicName) confirmMicName.textContent = selectedMicName;
            if (confirmLoopName) confirmLoopName.textContent = selectedLoopName;
        }
    }

    // Actualizar estado del Orb con Hysteresis / Peak-Hold anti-parpadeo
    function updateOrbState(orbEl, badgeEl, waveContainer, rmsLevel, channelType) {
        if (!orbEl || !badgeEl || !waveContainer) return;

        const now = Date.now();
        const bars = waveContainer.querySelectorAll(".wave-bar");
        const isMic = (channelType === "mic");

        // Si se detecta señal acústica clara, fijar hold time por 1.4s
        if (rmsLevel >= 0.0018) {
            if (isMic) {
                micHoldUntil = now + 1400;
            } else {
                loopHoldUntil = now + 1400;
            }
        }

        const holdUntil = isMic ? micHoldUntil : loopHoldUntil;
        const isActive = now < holdUntil;

        // Suavizado exponencial para ondas continuas y fluidas
        if (isMic) {
            smoothMicRMS = smoothMicRMS * 0.65 + rmsLevel * 0.35;
        } else {
            smoothLoopRMS = smoothLoopRMS * 0.65 + rmsLevel * 0.35;
        }
        const currentRMS = isMic ? smoothMicRMS : smoothLoopRMS;

        if (isActive) {
            // Estado Verde: Voz o audio activo detectado
            if (!orbEl.classList.contains("state-active")) {
                orbEl.className = "dynamic-orb state-active";
                badgeEl.innerHTML = SVG_CHECK_ICON;
            }
            waveContainer.classList.add("active");

            // Animar barras de onda con proporciones orgánicas
            bars.forEach((bar, idx) => {
                const multiplier = [0.8, 1.3, 1.8, 1.4, 0.9][idx] || 1.0;
                const dynamicHeight = Math.min(Math.max(6, Math.round(currentRMS * 750 * multiplier)), 26);
                bar.style.height = dynamicHeight + "px";
            });
        } else if (rmsLevel > 0.0003) {
            // Estado Naranja: Conectado en espera / silencio momentáneo
            if (!orbEl.classList.contains("state-loading")) {
                orbEl.className = "dynamic-orb state-loading";
                badgeEl.innerHTML = SVG_SPIN_ICON;
            }
            waveContainer.classList.remove("active");
            bars.forEach(bar => { bar.style.height = "6px"; });
        } else {
            // Estado Rojo: Sin señal o dispositivo desconectado
            if (!orbEl.classList.contains("state-error")) {
                orbEl.className = "dynamic-orb state-error";
                badgeEl.innerHTML = SVG_X_ICON;
            }
            waveContainer.classList.remove("active");
            bars.forEach(bar => { bar.style.height = "6px"; });
        }
    }

    // Cargar lista de dispositivos en los selectores de onboarding
    async function populateDeviceSelectors() {
        if (!window.DLT_Devices) return;
        const devices = await window.DLT_Devices.fetch();
        if (!devices) return;

        if (micSelect) {
            micSelect.innerHTML = '<option value="">Predeterminado del Sistema (Mic2)</option>';
            (devices.inputs || []).forEach(inp => {
                const opt = document.createElement("option");
                opt.value = inp.id;
                opt.textContent = inp.name;
                if (inp.is_default) {
                    opt.selected = true;
                    selectedMicId = inp.id;
                    selectedMicName = inp.name;
                }
                micSelect.appendChild(opt);
            });
        }

        if (loopSelect) {
            loopSelect.innerHTML = '<option value="">Predeterminado del Sistema (Monitor)</option>';
            (devices.loopbacks || []).forEach(lb => {
                const opt = document.createElement("option");
                opt.value = lb.id;
                opt.textContent = lb.name;
                if (lb.is_default) {
                    opt.selected = true;
                    selectedLoopId = lb.id;
                    selectedLoopName = lb.name;
                }
                loopSelect.appendChild(opt);
            });
        }
    }

    // Eventos de selección de dispositivos
    if (micSelect) {
        micSelect.addEventListener("change", async (e) => {
            selectedMicId = e.target.value;
            const selectedOpt = e.target.options[e.target.selectedIndex];
            selectedMicName = selectedOpt ? selectedOpt.textContent : "Micrófono";
            if (window.DLT_Devices) {
                await window.DLT_Devices.select(selectedMicId, selectedLoopId);
            }
        });
    }

    if (loopSelect) {
        loopSelect.addEventListener("change", async (e) => {
            selectedLoopId = e.target.value;
            const selectedOpt = e.target.options[e.target.selectedIndex];
            selectedLoopName = selectedOpt ? selectedOpt.textContent : "Audio PC";
            if (window.DLT_Devices) {
                await window.DLT_Devices.select(selectedMicId, selectedLoopId);
            }
        });
    }

    // Slider de Sensibilidad VAD (Sincronizado entre pantallas)
    function onSliderChange(val) {
        currentVADThreshold = parseFloat(val);
        const displayVal = Math.round((1.0 - currentVADThreshold) * 100) + "%";
        if (micSliderVal) micSliderVal.textContent = displayVal;
        if (loopSliderVal) loopSliderVal.textContent = displayVal;
        if (micSlider) micSlider.value = currentVADThreshold;
        if (loopSlider) loopSlider.value = currentVADThreshold;

        if (window.DLT_Devices) {
            window.DLT_Devices.setVADThreshold(currentVADThreshold);
        }
    }

    if (micSlider) {
        micSlider.addEventListener("input", (e) => onSliderChange(e.target.value));
    }
    if (loopSlider) {
        loopSlider.addEventListener("input", (e) => onSliderChange(e.target.value));
    }

    // Navegación de botones
    if (micNextBtn) {
        micNextBtn.addEventListener("click", () => setStep(2));
    }
    if (loopBackBtn) {
        loopBackBtn.addEventListener("click", () => setStep(1));
    }
    if (loopNextBtn) {
        loopNextBtn.addEventListener("click", () => setStep(3));
    }
    if (confirmBackBtn) {
        confirmBackBtn.addEventListener("click", () => setStep(2));
    }

    // Finalizar Onboarding y pasar al Dashboard
    if (confirmStartBtn) {
        confirmStartBtn.addEventListener("click", async () => {
            if (window.DLT_Devices) {
                await window.DLT_Devices.select(selectedMicId, selectedLoopId);
            }

            // Iniciar modo de grabación real en backend
            try {
                await fetch("/api/mode", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ mode: "live" })
                });
            } catch (err) {}

            try {
                localStorage.setItem("dlt_onboarding_complete", "true");
                localStorage.setItem("dlt_saved_mic_id", selectedMicId);
                localStorage.setItem("dlt_saved_mic_name", selectedMicName);
                localStorage.setItem("dlt_saved_loop_id", selectedLoopId);
                localStorage.setItem("dlt_saved_loop_name", selectedLoopName);
            } catch (e) {}

            updateHeaderDeviceInfo();
            overlay.classList.add("hidden");
            if (window.DLT_Stream) {
                window.DLT_Stream.triggerToast("Sesión iniciada. Listo para transcribir");
            }
        });
    }

    // Botón de Cierre / Saltar Onboarding
    const onboardingCloseBtn = document.getElementById("onboarding-close-btn");
    if (onboardingCloseBtn) {
        onboardingCloseBtn.addEventListener("click", async () => {
            try {
                await fetch("/api/mode", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ mode: "live" })
                });
            } catch (err) {}

            try {
                localStorage.setItem("dlt_onboarding_complete", "true");
            } catch (e) {}

            overlay.classList.add("hidden");
            if (window.DLT_Stream) {
                window.DLT_Stream.triggerToast("Sesión en Vivo activa");
            }
        });
    }

    // Botón "Probar Dispositivos" en el Header del Dashboard
    if (testDevicesHeaderBtn) {
        testDevicesHeaderBtn.addEventListener("click", async () => {
            resetSpeechBoxes();
            overlay.classList.remove("hidden");
            setStep(1);
            try {
                await fetch("/api/mode", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ mode: "test" })
                });
            } catch (err) {}
        });
    }

    function updateHeaderDeviceInfo() {
        if (activeMicName) activeMicName.textContent = selectedMicName;
        if (activeLoopName) activeLoopName.textContent = selectedLoopName;
    }

    // Escuchar eventos en vivo del WebSocket
    if (window.DLT_WS) {
        window.DLT_WS.on("audio_levels", (data) => {
            if (currentStep === 1) {
                updateOrbState(micOrb, micBadgeIcon, micWaveBars, data.mic_rms || 0, "mic");
            } else if (currentStep === 2) {
                updateOrbState(loopOrb, loopBadgeIcon, loopWaveBars, data.loopback_rms || 0, "loop");
            }
        });

        function handleSpeechPreview(data) {
            const text = (data && data.text ? data.text : "").trim();
            if (!text) return;

            if (currentStep === 1 && micSpeechBox) {
                micSpeechBox.textContent = "« " + text + " »";
                micSpeechBox.classList.add("has-speech");
            } else if (currentStep === 2 && loopSpeechBox) {
                loopSpeechBox.textContent = "« " + text + " »";
                loopSpeechBox.classList.add("has-speech");
            }
        }

        window.DLT_WS.on("test_transcript", handleSpeechPreview);
        window.DLT_WS.on("transcript", handleSpeechPreview);
    }

    // Inicialización del Onboarding
    async function init() {
        await populateDeviceSelectors();

        const isCompleted = (function() {
            try {
                return localStorage.getItem("dlt_onboarding_complete") === "true";
            } catch (e) {
                return false;
            }
        })();

        if (isCompleted) {
            try {
                selectedMicId = localStorage.getItem("dlt_saved_mic_id") || "";
                selectedMicName = localStorage.getItem("dlt_saved_mic_name") || selectedMicName;
                selectedLoopId = localStorage.getItem("dlt_saved_loop_id") || "";
                selectedLoopName = localStorage.getItem("dlt_saved_loop_name") || selectedLoopName;
            } catch (e) {}
            updateHeaderDeviceInfo();
            overlay.classList.add("hidden");
        } else {
            setStep(1);
            overlay.classList.remove("hidden");
            // Activar modo prueba temporal durante el asistente de calibración
            try {
                await fetch("/api/mode", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ mode: "test" })
                });
            } catch (err) {}
        }
    }

    init();
})();
