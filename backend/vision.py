"""
Análisis de expresiones faciales en video.

- Detección de rostro: YuNet (OpenCV Zoo), vía cv2.FaceDetectorYN.
- Clasificación de expresión: HSEmotion EfficientNet-B0 entrenado en AffectNet
  (8 clases), ejecutado con ONNX Runtime.

Los modelos se descargan una sola vez en backend/models/.
"""

import os
import threading
import urllib.request
from collections import Counter, deque

import cv2
import numpy as np
import onnxruntime as ort

MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")

FACE_MODEL_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "face_detection_yunet/face_detection_yunet_2023mar.onnx"
)
EMOTION_MODEL_URL = (
    "https://github.com/HSE-asavchenko/face-emotion-recognition/raw/main/models/"
    "affectnet_emotions/onnx/enet_b0_8_best_vgaf.onnx"
)

# Orden de salida del modelo HSEmotion de 8 clases (AffectNet).
EMOTION_LABELS = ["enojo", "desprecio", "asco", "miedo", "feliz", "neutral", "triste", "sorpresa"]
POSITIVE = {"feliz", "sorpresa"}
TENSION = {"enojo", "desprecio", "asco", "miedo", "triste"}
NO_FACE = "sin datos"

DISPLAY_NAMES = {
    "enojo": "Concentrado / Tensión",
    "desprecio": "Escéptico / Desacuerdo",
    "asco": "Disgusto / Desacuerdo",
    "miedo": "Alerta",
    "feliz": "Positiva / Agradable",
    "triste": "Serio",
    "sorpresa": "Atenta / Sorpresa",
    "neutral": "Neutral / Enfocado",
    NO_FACE: "Buscando rostro",
}

# Preprocesado de HSEmotion: 224x224 RGB normalizado como ImageNet.
EMOTION_INPUT_SIZE = 224
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

SMOOTHING_WINDOW = 4        # votos recientes (~3 s con un cuadro cada 750 ms)
MAX_OBSERVATION_AGE = 1.5   # segundos que una observación sigue siendo válida sin un cuadro nuevo


def _download(url, filename):
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, filename)
    if not os.path.exists(path):
        print(f"  [VISIÓN]: Descargando {filename}...")
        tmp_path = path + ".part"
        urllib.request.urlretrieve(url, tmp_path)
        os.replace(tmp_path, path)
    return path


class ExpressionAnalyzer:
    """Detecta el rostro más grande del cuadro y clasifica su expresión."""

    def __init__(self):
        self._face_detector = cv2.FaceDetectorYN.create(
            _download(FACE_MODEL_URL, "face_detection_yunet_2023mar.onnx"), "", (320, 240),
            score_threshold=0.7,
        )
        self._emotion_model = ort.InferenceSession(
            _download(EMOTION_MODEL_URL, "enet_b0_8_best_vgaf.onnx"),
            providers=["CPUExecutionProvider"],
        )
        self._emotion_input = self._emotion_model.get_inputs()[0].name
        self._lock = threading.Lock()

    def detect_face(self, bgr):
        h, w = bgr.shape[:2]
        self._face_detector.setInputSize((w, h))
        _, faces = self._face_detector.detect(bgr)
        if faces is None or len(faces) == 0:
            return None
        x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])[:4]
        x0, y0 = max(int(x), 0), max(int(y), 0)
        x1, y1 = min(int(x + fw), w), min(int(y + fh), h)
        if x1 <= x0 or y1 <= y0:
            return None
        return x0, y0, x1 - x0, y1 - y0

    def classify(self, bgr, box):
        x, y, w, h = box
        face = cv2.cvtColor(bgr[y:y + h, x:x + w], cv2.COLOR_BGR2RGB)
        face = cv2.resize(face, (EMOTION_INPUT_SIZE, EMOTION_INPUT_SIZE)).astype(np.float32) / 255.0
        face = (face - IMAGENET_MEAN) / IMAGENET_STD
        logits = self._emotion_model.run(None, {self._emotion_input: face.transpose(2, 0, 1)[np.newaxis]})[0][0]
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        best = int(probs.argmax())
        return EMOTION_LABELS[best], float(probs[best])

    def analyze(self, image_bytes):
        bgr = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("No se pudo decodificar la imagen")
        with self._lock:
            box = self.detect_face(bgr)
            if box is None:
                return None, NO_FACE, 0.0
            expression, confidence = self.classify(bgr, box)
        return box, expression, confidence


class Session:
    """Acumula las expresiones observadas durante una llamada y genera el resumen."""

    def __init__(self):
        self.votes = deque(maxlen=SMOOTHING_WINDOW)
        self.received = 0
        self.with_face = 0
        self.confidence_sum = 0.0
        self.last_time = 0.0
        self.last_expression = NO_FACE
        self.segments = []  # [inicio, fin, expresión]

    def smooth(self, expression):
        """Votación por mayoría entre los últimos cuadros para evitar parpadeos."""
        if expression == NO_FACE:
            self.votes.clear()
            return NO_FACE
        self.votes.append(expression)
        return Counter(self.votes).most_common(1)[0][0]

    def _append(self, start, end, expression):
        if end <= start:
            return
        if self.segments and self.segments[-1][2] == expression and abs(self.segments[-1][1] - start) < 1e-6:
            self.segments[-1][1] = end
        else:
            self.segments.append([start, end, expression])

    def _advance(self, elapsed):
        elapsed = max(elapsed, self.last_time)
        valid_until = min(elapsed, self.last_time + MAX_OBSERVATION_AGE)
        self._append(self.last_time, valid_until, self.last_expression)
        self._append(valid_until, elapsed, NO_FACE)
        self.last_time = elapsed

    def record(self, elapsed, expression, confidence):
        self._advance(elapsed)
        self.received += 1
        if expression != NO_FACE:
            self.with_face += 1
            self.confidence_sum += confidence
        self.last_expression = expression

    def summary(self, elapsed):
        self._advance(elapsed)
        self.last_expression = NO_FACE

        seconds = {label: 0.0 for label in EMOTION_LABELS}
        changes = 0
        streak = longest_streak = 0.0
        previous = NO_FACE
        for start, end, expression in self.segments:
            duration = end - start
            if expression != NO_FACE:
                seconds[expression] += duration
                if previous != NO_FACE and previous != expression:
                    changes += 1
            streak = streak + duration if expression in TENSION else 0.0
            longest_streak = max(longest_streak, streak)
            previous = expression

        observed = sum(seconds.values())
        positive = sum(seconds[e] for e in POSITIVE) / observed if observed else 0.0
        tension = sum(seconds[e] for e in TENSION) / observed if observed else 0.0
        coverage = self.with_face / self.received if self.received else 0.0
        duration = self.last_time
        return {
            "duration_s": round(duration, 3),
            "frames_received": self.received,
            "frames_with_face": self.with_face,
            "coverage": round(coverage, 4),
            "coverage_pct": round(coverage * 100, 2),
            "observed_s": round(observed, 3),
            "unknown_s": round(max(0.0, duration - observed), 3),
            "dominant": max(seconds, key=seconds.get) if observed else NO_FACE,
            "positive_ratio": round(positive, 4),
            "positive_ratio_pct": round(positive * 100, 2),
            "tension_ratio": round(tension, 4),
            "tension_ratio_pct": round(tension * 100, 2),
            "longest_tension_streak_s": round(longest_streak, 3),
            "changes_per_minute": round(changes * 60 / duration, 3) if duration else 0.0,
            "mean_confidence": round(self.confidence_sum / self.with_face, 4) if self.with_face else 0.0,
            "expression_seconds": {k: round(v, 3) for k, v in seconds.items()},
        }
