# Tekit

Plataforma de chat y videollamadas. Al colgar una llamada, publica en el chat la grabación, la transcripción y un resumen de las expresiones faciales.

## Requisitos

- Python 3.9 o superior
- Chrome o Edge (para los subtítulos en vivo)
- Internet la primera vez (descarga ~480 MB de modelos)

## Ejecutar

```bash
./run.sh
```

Abre `http://127.0.0.1:8000`. En Windows, usa Git Bash. Para terminar, pulsa `Ctrl+C`.

## Modelos

Todo se procesa en el servidor local:

- **Voz a texto:** Whisper `small` (faster-whisper). Cámbialo con `WHISPER_MODEL=base ./run.sh` para mayor velocidad.
- **Rostro:** YuNet (OpenCV).
- **Expresión:** HSEmotion EfficientNet-B0 (AffectNet).

Los subtítulos en vivo usan el reconocimiento de voz del navegador.

### Descarga de modelos

Se descargan solos la primera vez que arranca la app. Para obtenerlos a mano (por ejemplo, sin internet en el equipo de destino):

| Modelo | Enlace | Dónde va |
|---|---|---|
| Whisper `small` | [Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small) (otros tamaños: [Systran en Hugging Face](https://huggingface.co/Systran)) | Caché de Hugging Face (`~/.cache/huggingface/hub`) |
| YuNet | [face_detection_yunet_2023mar.onnx](https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx) | `backend/models/` |
| HSEmotion EfficientNet-B0 | [enet_b0_8_best_vgaf.onnx](https://github.com/HSE-asavchenko/face-emotion-recognition/raw/main/models/affectnet_emotions/onnx/enet_b0_8_best_vgaf.onnx) | `backend/models/` |

## Estructura

```
backend/    servidor FastAPI, transcripción (speech.py) y visión (vision.py)
frontend/   interfaz (HTML, CSS, JavaScript)
run.sh      instala dependencias y arranca la app
```

## Limitaciones

- Las videollamadas no conectan a varias personas: solo graban al usuario local.
- Los mensajes no se guardan al recargar la página.
- Inferir emociones a partir de la cara es impreciso; no lo uses para evaluar a personas.
