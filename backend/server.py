#!/usr/bin/env python3
"""
Servidor de Tekit (FastAPI + Uvicorn).

- Sirve el frontend (../frontend).
- /api/transcribe: transcripción de la grabación con Whisper (speech.py).
- /api/vision/*: análisis de expresiones faciales en vivo (vision.py).

Los modelos se cargan en segundo plano al arrancar; la primera vez se descargan.
"""

import os
import sys
import tempfile
import threading
import webbrowser

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

import speech
import vision

PORT = 8000
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")

# =============================================================================
# 1. CARGA DE MODELOS EN SEGUNDO PLANO
# =============================================================================
transcriber = None
analyzer = None
load_errors = {}

vision_session = vision.Session()
vision_lock = threading.Lock()


def load_transcriber():
    global transcriber
    try:
        print(f"  [VOZ]: Cargando Whisper '{speech.MODEL_SIZE}'...")
        transcriber = speech.Transcriber()
        print(f"  [VOZ]: Whisper '{transcriber.model_size}' listo ({transcriber.device}).")
    except Exception as err:
        load_errors["speech"] = str(err)
        print(f"  [VOZ ERROR]: {err}")


def load_analyzer():
    global analyzer
    try:
        analyzer = vision.ExpressionAnalyzer()
        print("  [VISIÓN]: YuNet + HSEmotion listos.")
    except Exception as err:
        load_errors["vision"] = str(err)
        print(f"  [VISIÓN ERROR]: {err}")


# =============================================================================
# 2. APLICACIÓN FASTAPI
# =============================================================================
app = FastAPI(
    title="Tekit",
    description="Servicio de conferencias, transcripción de voz y análisis de video",
    version="3.0.0",
)


@app.on_event("startup")
def on_startup():
    threading.Thread(target=load_analyzer, daemon=True).start()
    threading.Thread(target=load_transcriber, daemon=True).start()


# Permitir CORS para localhost, redes locales y file:// (origen null)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_cache_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@app.get("/api/health")
def get_health():
    return {
        "status": "online",
        "speech_ready": transcriber is not None,
        "vision_ready": analyzer is not None,
        "whisper_model": speech.MODEL_SIZE,
        "errors": load_errors,
    }


def require(model, name):
    if model is None:
        detail = load_errors.get(name) or "El modelo todavía se está cargando, inténtalo en unos segundos."
        raise HTTPException(status_code=503, detail=detail)
    return model


# Las rutas son funciones síncronas: FastAPI las ejecuta en un hilo aparte
# para que la inferencia no bloquee el servidor.
@app.post("/api/transcribe")
def transcribe_audio(audio: UploadFile = File(...), lang: str = Form("es-ES")):
    """Transcribe la grabación de la llamada (webm, ogg, wav...) con Whisper."""
    model = require(transcriber, "speech")
    suffix = os.path.splitext(audio.filename or "")[1] or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
        temp_file.write(audio.file.read())
        temp_path = temp_file.name
    try:
        language, lines = model.transcribe(temp_path, lang)
    except Exception as err:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(err)})
    finally:
        os.remove(temp_path)

    speaker = "You" if language == "en" else "Tú"
    return {
        "status": "success",
        "language": language,
        "text": " ".join(line["text"] for line in lines),
        "transcription": [{**line, "speaker": speaker} for line in lines],
    }


@app.post("/api/vision/reset_session")
def vision_reset_session():
    global vision_session
    with vision_lock:
        vision_session = vision.Session()
    return {"status": "success"}


@app.post("/api/vision/analyze_frame")
def vision_analyze_frame(frame: UploadFile = File(...), elapsed: float = Form(0.0)):
    """Detecta el rostro del cuadro y clasifica su expresión."""
    model = require(analyzer, "vision")
    try:
        box, expression, confidence = model.analyze(frame.file.read())
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))

    with vision_lock:
        smoothed = vision_session.smooth(expression)
        vision_session.record(elapsed, smoothed, confidence)

    x, y, w, h = box or (0, 0, 0, 0)
    return {
        "status": "success",
        "found": box is not None,
        "box": {"x": x, "y": y, "w": w, "h": h},
        "expression": smoothed,
        "expression_display": vision.DISPLAY_NAMES.get(smoothed, smoothed.capitalize()),
        "confidence": round(confidence, 4),
        "elapsed": elapsed,
    }


@app.post("/api/vision/finish_session")
def vision_finish_session(elapsed: float = Form(0.0)):
    """Cierra la sesión de video y devuelve el resumen de expresiones de la llamada."""
    with vision_lock:
        if vision_session.received == 0:
            return {"status": "empty", "summary": None}
        summary = vision_session.summary(elapsed)
    return {"status": "success", "summary": summary}


# Servir página principal y archivos estáticos del frontend
@app.get("/", response_class=HTMLResponse)
def read_index():
    with open(os.path.join(FRONTEND_DIR, "index.html"), "r", encoding="utf-8") as f:
        return f.read()


app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")


# =============================================================================
# 3. LIBERACIÓN DE PUERTO Y LANZAMIENTO DEL SERVIDOR
# =============================================================================
def release_port_if_busy(port: int):
    """
    Si una instancia previa de Python o Node quedó reteniendo el puerto,
    la libera para evitar el error OSError [WinError 10048].
    """
    if sys.platform == "win32":
        try:
            import subprocess, time
            cmd = f'netstat -ano | findstr :{port}'
            output = subprocess.check_output(cmd, shell=True).decode()
            current_pid = os.getpid()
            killed = False
            for line in output.strip().split('\n'):
                parts = line.strip().split()
                if len(parts) >= 5 and "LISTENING" in parts:
                    pid = int(parts[-1])
                    if pid != current_pid and pid > 0:
                        print(f"  [AVISO]: Liberando puerto {port} ocupado por proceso PID {pid}...")
                        subprocess.call(f"taskkill /F /PID {pid}", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        killed = True
            if killed:
                time.sleep(1.2)  # Pausa breve para que el kernel de Windows libere el socket TCP
        except Exception:
            pass


def main():
    target_port = PORT
    release_port_if_busy(target_port)
    url = f"http://127.0.0.1:{target_port}"
    print("=" * 60)
    print("  TEKIT - FASTAPI + WHISPER + VISIÓN")
    print("=" * 60)
    print(f"  Servidor iniciado en: {url} (o http://localhost:{target_port})")
    print(f"  Voz a texto: Whisper '{speech.MODEL_SIZE}' (faster-whisper)")
    print("  Expresiones: YuNet + HSEmotion (ONNX Runtime)")
    print("  Abriendo navegador...")
    print("=" * 60)

    try:
        webbrowser.open(url)
    except Exception:
        pass

    try:
        uvicorn.run(app, host="0.0.0.0", port=target_port, log_level="info")
    except OSError as e:
        alt_port = 8080 if target_port == 8000 else 8000
        print(f"  [AVISO]: Error en puerto {target_port} ({e}), intentando en puerto alternativo {alt_port}...")
        release_port_if_busy(alt_port)
        webbrowser.open(f"http://127.0.0.1:{alt_port}")
        uvicorn.run(app, host="0.0.0.0", port=alt_port, log_level="info")


if __name__ == "__main__":
    main()
