# Registro de cambios — PDF Studio

## 1.0.0 — 2026-12-15 (estable)
- Tema opcional **Tahoe Blue** (ventana #101C30, barras #203753, paneles #1B304B, acento #80B6FA,
  texto #DBE8F9) con vidrio líquido simulado; selector de tres temas en Preferencias, guardado en
  QSettings (`prefs/theme = tahoe`) y compatible con las preferencias anteriores (`dark`, `system`).
- Contraste comprobado (texto ≥ 7:1, secundario y acento ≥ 4,5:1) en `test_v100.py`.
- Paquetes RPM (Fedora 45) y Flatpak (KDE 6.10) 1.0.0 verificados: instalación, actualización desde
  0.9.x y desinstalación; síntesis neuronal real (Kokoro) dentro del sandbox Flatpak.
- Sin otras funciones nuevas respecto a 0.9.3.

## 0.9.3 — 2026-12-15
- Lectura en voz alta con voces neuronales locales (Kokoro 82M y Piper con sherpa-onnx).

## 0.9.2 — 2026-12-15
- Iconos del menú con el color del tema; volver al editor desde Inicio conservando el estado.

## 0.9.1 y anteriores
- Ver `ROADMAP.md` (historial detallado por versión).
