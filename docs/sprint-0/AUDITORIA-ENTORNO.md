# Auditoría del entorno — Sprint 0

Fecha: 2026-11-28. Comprobado con comandos en la máquina de desarrollo; nada de esto se instaló en esta sesión.

## Disponible

| Herramienta | Versión | Uso en ASES |
|---|---|---|
| Node.js / npm | 24.20.0 / 11.19.0 | Frontend React/TypeScript, Vite |
| Python | 3.12.10 (`C:\Users\User\AppData\Local\Programs\Python\Python312`) | Motor de ingeniería |
| Git | 2.55.0 | Control de versiones |
| Microsoft Edge WebView2 Runtime | instalado | Requisito de ejecución de Tauri en Windows |

## Instalado o pendiente para el andamiaje

| Herramienta | Motivo | Estado |
|---|---|---|
| Rust (rustup, cargo, toolchain `stable-x86_64-pc-windows-msvc`) | Tauri compila el shell en Rust | **Instalado** el 2026-11-28 con aprobación: `winget install Rustlang.Rustup` (rustup 1.29.3, rustc/cargo 1.100.1) en `%USERPROFILE%\.cargo`. Verificado: `cargo new` + `cargo run` enlaza con MSVC |
| Visual Studio Build Tools (C++ / MSVC, Windows SDK) | Enlazador que exige Rust MSVC | **Instalado** el 2026-11-28 con winget: Build Tools 2022 17.14.45 (`C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools`), componente VC.Tools.x86.x64 y Windows SDK 10.0.26100.0, verificados con vswhere |
| pvlib, NumPy, SciPy, Pandas, Pint, Shapely, jsonschema, pytest | Motor de ingeniería | **Instalado** el 2026-11-28 con aprobación en `.venv` (Python 3.12.10) desde PyPI; versiones exactas en `engine/requirements.lock` |
| pytest-cov | Medir cobertura de ramas (RNF-11) | Pendiente de instalar (autorizado) |
| PyInstaller 6.22.3 (+ altgraph, pefile, pyinstaller-hooks-contrib, pywin32-ctypes) | Empaquetar el motor para el instalador (RNF-13) | **Instalado** el 2026-11-28 en `.venv` con autorización general del responsable; versiones en `engine/requirements-build.lock`. Licencia GPLv2+ con excepción que permite distribuir programas no libres |
| `tauri-plugin-dialog` 2, Vitest 3, jsdom 26, Testing Library 16 | Diálogo de archivos; pruebas de UI | **Instalado** el 2026-11-28; fijado en `app/package-lock.json` y `app/src-tauri/Cargo.lock` |
| Paquetes npm del shell (`app/package.json`) | Tauri CLI y API, React, Vite, TypeScript | **Instalado** el 2026-11-28 con aprobación: `create-tauri-app` (plantilla react-ts) + `npm install`, 28 paquetes, 0 vulnerabilidades según `npm audit`; versiones fijadas en `app/package-lock.json` |
| GitHub CLI (`gh`) | PR y CI desde terminal | Opcional |

## Recursos de la máquina

- RAM: 7,7 GB en total; unos 0,8 GB libres en el momento de la auditoría. La compilación de Rust/Tauri es intensiva: conviene cerrar aplicaciones y limitar los trabajos de compilación en paralelo (`CARGO_BUILD_JOBS=2`).
- Disco C: 41 GB libres de 237 GB.
- El equipo de referencia de la ERS (4 núcleos, 8 GB, SSD) es similar a esta máquina; las metas RNF-01/02 se medirán aquí.

## Repositorio

- Clonado en `C:\Users\User\AviTech-Solar-Studio`, **fuera de OneDrive**, para evitar el problema de `node_modules` que hubo en el portal de inversiones.
- Remoto: `https://github.com/Avismaelg/AviTech-Solar-Studio` (vacío al clonar).
