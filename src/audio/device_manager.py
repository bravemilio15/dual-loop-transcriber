import subprocess
import sys
from src.utils.logger import setup_logger

logger = setup_logger("DeviceManager")


def list_audio_devices() -> dict:
    """
    Enumera los dispositivos de micrófono y monitores de audio del sistema (Loopback)
    con nombres descriptivos y legibles.
    """
    inputs = []
    loopbacks = []

    # 1. En Linux, consultar fuentes de PipeWire/PulseAudio con pactl
    if sys.platform != "win32":
        try:
            def_src = ""
            def_sink = ""
            res_def_src = subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True, timeout=1.5)
            if res_def_src.returncode == 0:
                def_src = res_def_src.stdout.strip()

            res_def_sink = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=1.5)
            if res_def_sink.returncode == 0:
                def_sink = res_def_sink.stdout.strip()

            res = subprocess.run(["pactl", "list", "sources", "short"], capture_output=True, text=True, timeout=1.5)
            if res.returncode == 0:
                for line in res.stdout.strip().split("\n"):
                    if not line:
                        continue
                    parts = line.split("\t")
                    if len(parts) < 2:
                        continue
                    src_id, src_name = parts[0], parts[1]

                    if "monitor" in src_name:
                        # Monitor de salida (Audio del sistema / Loopback)
                        clean_name = src_name.replace(".monitor", "")
                        for prefix in ["alsa_output.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.", "alsa_output.pci-0000_01_00.1.", "alsa_output."]:
                            clean_name = clean_name.replace(prefix, "")

                        if "Headphones" in clean_name:
                            label = "Altavoces / Auriculares Principales"
                        elif "HDMI" in clean_name:
                            label = f"Salida Digital {clean_name}"
                        else:
                            label = f"Salida: {clean_name}"

                        is_def = (def_sink and def_sink in src_name)
                        loopbacks.append({
                            "id": src_name,
                            "name": f"{label}{' (Predeterminado)' if is_def else ''}",
                            "is_default": is_def
                        })
                    else:
                        # Fuente de entrada (Micrófono)
                        clean_name = src_name
                        for prefix in ["alsa_input.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.", "alsa_input."]:
                            clean_name = clean_name.replace(prefix, "")

                        if "Mic2" in clean_name or "Digital" in clean_name:
                            label = "Micrófono Integrado Laptop (Mic2)"
                        elif "Mic1" in clean_name or "Headphones" in clean_name:
                            label = "Micrófono Auriculares / Jack (Mic1)"
                        else:
                            label = f"Micrófono: {clean_name}"

                        # Priorizar micrófono digital integrado (Mic2)
                        is_def = ("Mic2" in clean_name) or ("Digital" in clean_name) or (def_src and def_src == src_name and "Mic1" not in clean_name)
                        inputs.append({
                            "id": src_name,
                            "name": f"{label}{' (Predeterminado)' if is_def else ''}",
                            "is_default": is_def
                        })
        except Exception as e:
            logger.warning(f"Error enumerando dispositivos en Linux con pactl: {e}")

    # Fallback con sounddevice si pactl no obtuvo resultados
    if not inputs:
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            default_in = sd.default.device[0] if sd.default.device else -1

            for idx, dev in enumerate(devices):
                if dev.get("max_input_channels", 0) > 0:
                    is_def = (idx == default_in)
                    inputs.append({
                        "id": str(idx),
                        "name": f"{dev.get('name', 'Mic')} ({idx}){' (Predeterminado)' if is_def else ''}",
                        "is_default": is_def
                    })
        except Exception:
            pass

    # En Windows, consultar WASAPI loopbacks
    if sys.platform == "win32":
        try:
            import pyaudiowpatch as pyaudio
            p = pyaudio.PyAudio()
            for dev in p.get_loopback_device_info_generator():
                loopbacks.append({
                    "id": str(dev["index"]),
                    "name": f"WASAPI: {dev['name']}",
                    "is_default": False
                })
            p.terminate()
        except Exception:
            pass

    return {
        "inputs": inputs,
        "loopbacks": loopbacks
    }
