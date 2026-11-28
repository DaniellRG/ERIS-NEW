"""
desktop/src-tauri/README.md — Documentación de la aplicación de escritorio Eris.

Esta aplicación de escritorio envuelve a Eris como una aplicación nativa
usando Tauri (Rust + frontend web).

## Instalación

```bash
cd desktop/src-tauri
cargo build --release
```

## Uso

```bash
# Ejecutar en modo desarrollo
cargo tauri dev

# Construir para distribución
cargo tauri build
```

## Estructura

- `src/main.rs` - Punto de entrada principal
- `Cargo.toml` - Dependencias de Rust
- `tauri.conf.json` - Configuración de Tauri

## Requisitos

- Rust 1.70+
- Node.js 16+ (para el frontend)
- Tauri CLI (`cargo install tauri-cli`)
