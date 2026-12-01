"""
Transcripción de voz a texto con Whisper (faster-whisper / CTranslate2).

Funciona en CPU en Windows, macOS y Linux, y usa la GPU NVIDIA si está disponible.
El modelo se descarga una sola vez desde Hugging Face y queda en caché.
Se puede cambiar el tamaño con la variable de entorno WHISPER_MODEL
(tiny, base, small, medium, large-v3...).
"""

import os

import ctranslate2
from faster_whisper import WhisperModel

MODEL_SIZE = os.environ.get("WHISPER_MODEL", "small")


class Transcriber:
    def __init__(self):
        use_cuda = ctranslate2.get_cuda_device_count() > 0
        self.device = "cuda" if use_cuda else "cpu"
        self.model_size = MODEL_SIZE
        self._model = WhisperModel(
            MODEL_SIZE,
            device=self.device,
            compute_type="float16" if use_cuda else "int8",
        )

    def transcribe(self, audio_path, lang):
        """Devuelve (idioma detectado, [{time: 'MM:SS', text}])."""
        language = None if not lang or lang == "auto" else lang.split("-")[0].lower()
        segments, info = self._model.transcribe(
            audio_path,
            language=language,
            vad_filter=True,  # descarta silencios para evitar texto inventado
            beam_size=5,
        )
        lines = []
        for segment in segments:
            text = segment.text.strip()
            if text:
                minutes, seconds = divmod(int(segment.start), 60)
                lines.append({"time": f"{minutes:02d}:{seconds:02d}", "text": text})
        return info.language, lines
