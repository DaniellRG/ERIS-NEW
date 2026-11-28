📋 CONTEXTO_ERIS.md — Documento de Contexto del Proyecto ERIS
Fecha: 12 de noviembre de 2026  
Versión: ERIS 4.0.1 "Constellation Prime"  
Estado: En desarrollo activo, funcional para uso diario con pruebas  
Repositorio: https://github.com/DaniellRG/ERIS-NEW.git
1. QUÉ ES ERIS
ERIS es un asistente de escritorio agéntico avanzado escrito en Python 3.14 con PyQt6. Está diseñado para funcionar localmente en Windows y Linux, con capacidades de IA agéntica que pueden ejecutar herramientas, controlar el sistema, gestionar memoria, hablar por voz y realizar tareas autónomas.
Características principales:
- Asistente agéntico con 14 agentes especializados + 15 sub-agentes
- ~525 herramientas (action modules)
- Cerebro NeuroSpheres (auto-creciente)
- Chat dual: Ollama (local) + Gemini (nube)
- TTS local: Kokoro-82M (español) + Edge TTS + Voicebox (clonación de voz)
- Memoria semántica/episódica + RAG
- Auto-evolución, laboratorio de pentest, simulación de mundo
- Interfaz de escritorio PyQt6 con orbe visual 3D
2. ARQUITECTURA DEL PROYECTO
ERIS-NEW/
├── main.py                    # Punto de entrada GUI (PyQt6, ~1186 líneas tras refactor)
├── eris_cli.py                # Entrada CLI (terminal, chat Ollama/Gemini)
├── core/                      # Núcleo del sistema
│   ├── app.py                 # Arranque headless (bootstrap)
│   ├── controller.py          # Lógica de negocio (sin Qt ni sesión Live)
│   ├── events.py              # Event bus pub/sub (thread-safe)
│   ├── shared_context.py      # Contexto compartido singleton (thread-safe)
│   ├── prompt_loader.py       # Carga de prompts modulares (fuente de verdad)
│   ├── prompt.txt             # Prompt del sistema (generado desde core/prompts/)
│   ├── tool_dispatcher.py     # Dispatch de herramientas
│   ├── tool_registry.py       # Registro de 525 tools
│   ├── tool_declarations.py   # Declaraciones LLM de 525 tools
│   ├── permission_gate.py     # Gate de seguridad (fail-closed para high/critical)
│   ├── shell_session.py       # Shell persistente (bash/powershell)
│   ├── tts_engine.py          # Motor de texto-a-voz (Edge, Kokoro, Voicebox, etc.)
│   ├── api_keys.json          # (NO está en git, contiene claves API)
│   ├── prompts/               # Secciones modulares del prompt (61 archivos .md)
│   │   ├── ORDER.txt
│   │   ├── build.py           # Genera core/prompt.txt byte-a-byte idéntico
│   │   └── *.md
│   └── ... (otros módulos core)
├── actions/                   # 309 módulos de herramientas (una por archivo)
│   ├── mobile_server.py       # Servidor salud/chat (puerto 8765, localhost + Bearer auth)
│   ├── api_server.py          # API REST (puerto 8080, localhost + Bearer auth)
│   ├── chat.py, calculator.py, code_sandbox.py, etc.
├── agents/                    # 14 sub-agentes especializados
├── skills/                    # 52 skills (SKILL.md cada una)
├── gui/                       # Interfaz gráfica (extraído de ui.py)
│   ├── styles.py              # Temas (6 temas, class C)
│   ├── widgets/               # Widgets: orb, glass, sidebar, chat, settings...
│   └── __init__.py
├── ui.py                      # Interfaz UI (~1186 líneas, MainWindow + ErisUI)
├── docs/                      # Documentación
│   └── superpowers/           # Specs y planes de desarrollo
├── tests/                     # Suite de pruebas (40 archivos pytest + test_all.py)
├── scripts/
│   ├── ci_seed.py             # Crea datos de prueba para clon fresco
│   └── metrics_ssot.py        # Fuente única de verdad de métricas
├── .github/workflows/ci.yml   # Pipeline CI (Windows + Linux, Python 3.14)
├── .gitignore                 # Ignora .env, api_keys.json, memory/*.json, data/*.json
├── AGENTS.md                  # Documentación para desarrolladores (SSOT)
├── CHANGELOG.md               # Historial de cambios
├── README.md                  # README del proyecto
└── metrics.json               # Métricas generadas por scripts/metrics_ssot.py
3. ESTADO DE DESARROLLO
✅ COMPLETADO (commiteado y pusheado a GitHub)
Fase	Tarea	Descripción	Commit
Fase 3	T1	Estado compartido en core/shared_context.py	78743f6
Fase 3	T2	core/controller.py (lógica sin Qt)	7171071
Fase 3	T3	core/events.py (EventBus)	6e53ffa
Fase 3	T4	gui/ completo (styles + 9 módulos de widgets)	8f901f1...5da8703
Fase 3	T5	core/app.py (bootstrap headless)	1212fcd
Fase 3	T6	core/prompts/ (61 secciones modulares)	6c70349
Fase 3	T7	tests/test_fase3_characterization.py (9 tests)	99ee991
Fase 4	—	scripts/metrics_ssot.py, metrics.json, README.md	e29abff
Seguridad	F-01 a F-03	Bind 127.0.0.1 + Bearer auth en /chat, API REST, WebSocket	a05cb2e
Seguridad	F-04 a F-06	permission_gate sin auto-aprobar medio, shell_session lista blanca, code_sandbox/calculator sin eval crudo	b3de106
Tests	T7	test_all.py arreglado: 178 PASS / 0 FAIL / 2 WARN	a3d2bfd
🔄 EN PROGRESO / PENDIENTE
Tarea	Descripción	Prioridad
Seguridad F-04	permission_gate.py: ya no auto-aprueba riesgo medio	✅ Hecho
Seguridad F-05	shell_session.py: lista blanca de comandos seguros	✅ Hecho
Seguridad F-06	code_sandbox.py y calculator.py: sin eval crudo	✅ Hecho
Integración Voicebox	Conectar Voicebox (puerto 17493) para voz clonada	En progreso
Refactor final	Partir MainWindow y ErisUI de ui.py a gui/main_window.py y gui/eris_ui.py	Pendiente
Tests consistentes	Estandarizar baseline (178 PASS / 0 FAIL / 2 WARN)	Pendiente
CI/CD	.github/workflows/ci.yml ejecutándose automáticamente	Creado, pendiente verificar en GitHub Actions
4. CONFIGURACIÓN DE SEGURIDAD (CRÍTICO)
Servidores expuestos (todos en 127.0.0.1):
Puerto	Servicio	Autenticación	Estado
8765	mobile_server (health + /chat)	Bearer token	✅ Seguro
8080	api_server (REST)	Bearer token	✅ Seguro
8766	WebSocket	Bearer token	✅ Seguro
8888	Web dashboard	Bearer token	✅ Seguro
NUNCA exponer estos puertos a 0.0.0.0 o a la red local sin autenticación.
Token de seguridad:
El token se genera automáticamente al arrancar si no existe. Configurar en config/api_keys.json:
{
  "tts_backend": "voicebox",
  "tts_voice": "NombreDeTuPerfil",
  "ERIS_MOBILE_TOKEN": "el_token_generado"
}
O como variable de entorno: ERIS_MOBILE_TOKEN=<token>
5. SISTEMA DE VOZ (TTS)
Backends disponibles:
Backend	Descripción	Requisitos
kokoro	Kokoro-82M local (voz ef_dora en español)	PyQt6 + deps
edge	Edge TTS de Windows (voces nativas)	Internet para primeras descargas
voicebox	Voicebox local en 127.0.0.1:17493	App de Voicebox abierta
sapi	Windows SAPI (100% offline)	Windows
elevenlabs	ElevenLabs API	API key + internet
Configurar voz en config/api_keys.json:
{
  "tts_backend": "voicebox",
  "tts_voice": "NombreDeTuPerfilDeVoz"
}
O para Edge TTS:
{
  "tts_backend": "edge",
  "tts_voice": "es-AR-TomasNeural"
}
6. CÓMO EJECUTAR ERIS
Requisitos previos:
- Python 3.14 (recomendado) o 3.12+
- Git
- Ollama instalado y ejecutando (ollama serve, modelo qwen3:8b)
- .venv creado y activado
Pasos de instalación:
# 1. Clonar el repositorio
git clone https://github.com/DaniellRG/ERIS-NEW.git
cd ERIS-NEW

# 2. Crear entorno virtual
python -m venv .venv
.venv\Scripts\activate

# 3. Instalar dependencias
pip install --upgrade pip
pip install -r requirements.txt

# 4. Crear archivo de configuración
# Editar config/api_keys.json con tus claves API y configuración

# 5. Sembrar datos de prueba (para clon fresco)
python scripts/ci_seed.py

# 6. Arrancar Eris
python main.py
Comandos de prueba:
# Suite completa de tests
python test_all.py

# Suite de pytest
python -m pytest tests/ -q

# Compile check de un archivo
python -m py_compile core/app.py

# Generar métricas SSOT
python scripts/metrics_ssot.py
7. FORMATO DE COMANDOS Y TOOLS
ERIS usa un sistema de herramientas modulares. Cada tool está en actions/ y se registra en core/tool_registry.py y core/tool_declarations.py.
Ejemplo de tool:
# actions/mi_tool.py
def mi_tool(parameters: dict, player=None) -> str:
    # lógica aquí
    return "Resultado"
Registro en core/tool_registry.py:
_TOOLS["mi_tool"] = ("actions.mi_tool", "mi_tool")
Declaración en core/tool_declarations.py:
{
    "name": "mi_tool",
    "description": "Descripción de la herramienta",
    "parameters": {
        "type": "OBJECT",
        "properties": {...},
        "required": [...]
    }
}
8. REGLAS DE ORO PARA DESARROLLADORES
1. Nunca commitear secretos: config/api_keys.json, .env, memory/*.json, data/*.json están en .gitignore.
2. Tool sync sagrada: Si agregas/remueves herramientas, edita AMBOS tool_registry.py y tool_declarations.py, luego verifica con scripts/validate_tools.py.
3. Bind siempre a 127.0.0.1: Los servidores nunca deben exponerse a 0.0.0.0 excepto con ERIS_ALLOW_PUBLIC=1 explícito.
4. Fail-closed en seguridad: permission_gate deniega por defecto herramientas de riesgo medio/alto/crítico sin UI.
5. Tests antes de commit: Siempre correr test_all.py y pytest tests/ antes de commitear.
6. Conventional commits: Formato tipo(ámbito): descripción (ej. feat(eris): agregar widget).
9. COMANDOS RÁPIDOS PARA OTRA IA
# Ver estado del proyecto
git status
git log --oneline -10

# Ejecutar tests
python test_all.py
python -m pytest tests/ -q

# Validar sincronización de tools
python scripts/validate_tools.py

# Generar métricas SSOT
python scripts/metrics_ssot.py

# Arrancar Eris
.venv\Scripts\python.exe main.py

# Verificar versión de Python
python --version
10. CONTACTO Y RECURSOS
- Repositorio: https://github.com/DaniellRG/ERIS-NEW
- Autor: DaniellRG
- Versión: 4.0.1 "Constellation Prime"
- Documentación interna: docs/superpowers/ (specs y planes)
- AGENTS.md: Reglas y convenciones del proyecto
- CHANGELOG.md: Historial de cambios por versión
Fin del documento. Este archivo debe ser leído por cualquier agente o desarrollador que se una al proyecto para entender el contexto completo de ERIS.
