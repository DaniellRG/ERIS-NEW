"""What the permission gate knows about each tool: the gate asks for the rest.

One line per tool in ``_TABLE``::

    tool: actions that run without asking / actions that ask / actions of high risk

``-`` is a call without an action (the tool's own default) and ``*`` a tool that has
no actions at all (a name of two words is written with ``_``). The three groups:

- **safe**: reads, searches, plays, reminds, writes in ERIS's own notes and memory,
  or changes something the owner sees and undoes in a second (volume, a window).
- **ask** (medium): leaves the PC, edits or deletes something of the owner's, runs code
  the gate can see, or types and clicks for him. It runs by itself when the owner turned
  the questions off (``ask_user_enabled=false``), as every medium risk does.
- **high**: installs, reads credentials, turns the PC off, loosens ERIS's own limits, or runs something the
  gate cannot see. Never without the owner.

A tool or an action that is not here is *unknown*: high risk, so it asks, and with nobody
to ask it does not run. ``tests/test_known_actions.py`` fails while a declared action is
missing: a new tool is classified on purpose, never by default.
"""
from __future__ import annotations

_TABLE = """
show_expression: *
app_discovery: - status search
computer_settings: - volume brightness minimize notification
desktop_control: - list_windows list_detailed list_apps minimize maximize restore focus search cascade tile_horizontal tile_vertical minimize_all restore_all set_opacity always_on_top open_app what_did_i_do / close close_app
file_processor: - info describe word_count summarize to_bullet extract_text analyze validate / convert trim format fix compress
uia_control: - list_windows inspect find / click type
open_app: *
system_monitor: - report cpu ram disk gpu network battery temperature uptime processes status / / kill
weather_report: *
window_manager: - list list_monitors focus move_to_monitor minimize maximize snap organize / close
cancion_generator: - help componer generar_letra play history generos estilos
code_helper: explain help / - write edit run build verify_project auto
document_creator: word excel powerpoint text
document_handler: - help create_word create_pptx create_excel create_pdf create_txt create_csv read info open summarize interpret translate convert_to_pdf merge_pdfs split_pdf what_i_wrote working_doc list_recent
goals: - add list update progress / delete
gustos: - list_all eris_add eris_remove historial user_add user_remove categorias eris_categoria_list user_categoria_list / reset
relationship: - status set_apodo set_name set_trato add_note remember bond bond_window
knowledge_base: - add search list get update stats export / delete
notifications: - send / config
reminder: *
rules_engine: - list
scheduler: - add list remove / clear
user_profile: - get_profile update add_preference get_habits get_stats
code_review: - review security style history stats quick review_diff pr
codebase: - stats tree functions classes imports search glob grep deps duplicates structure unused summary
dev_agent: - explore status / implement test git_flow github_push full_pipeline verify_all fix_errors restart / rewrite_git_history
git_control: - status log diff show reflog worktree_list / add commit push pull branch checkout merge remote init tag push_tags gc rm stash stash_pop reset reset_hard clean subir worktree_add worktree_remove github_create_repo github_set_remote / force_push filter_branch credential
github_pr: - pr_list pr_view pr_checks / pr_create / pr_merge
todowrite: - add list update delete clear in_progress completed cancelled count
tool_creator: / / *
vscode_controller: - open open_file open_folder diff list_ext search reopen status stop_watch / live_server stop_server watch new_file / install_ext exec_cmd
ide_integration: - detect read explain / edit edit_line edit_lines delete_lines delete_text create_file insert_at_line edit_in_editor
code_assistant: *
project_builder: / *
web_generator: list memory / create reset
web_designer: - help analyze preview memory stop / create serve
react_designer: - help preview memory stop / create dev build / install
angular_designer: - help preview memory stop / create dev build / install
vue_designer: - help preview memory stop / create dev build / install
next_designer: - help preview memory stop / create dev build / install
send_message: / *
telegram_bot: - status send_message start_bot / send_file stop_bot
phone_control: status mirror apps open_app open_url search ui screenshot battery home back recent scroll / tap tap_text swipe text unlock
unified_communications: / *
whatsapp: read list_contacts / send add_contact
gmail_control: list read search count folders / send
rgb_control: - status devices set off brightness scene effect / add_device remove_device config
smart_home: - status devices / control all_off scene add_device
accessibility: - read_screen magnifier narrator high_contrast dictation
accessibility_overlay: - status magnifier read_selection high_contrast
contextual_control: - set_volume set_brightness set_power_plan set_dnd adjust_context
human_mouse: move hover scroll scroll_to_element position screen_size window_move window_resize window_minimize window_maximize window_restore window_snap / click double_click right_click middle_click drag type select_text window_close
native_ui: list_windows focus_window / type_in_window click_center
proactive_automation: list_rules trigger_check / add_rule delete_rule
screen_reader: - read_screen read_region find_text read_image status
super_search: - find_file find_content find_app find_recent find_by_type find_by_date find_everything
deep_research: - research analyze history
auto_programmer: list_tools / plan_code test_tool / - create_tool fix_tool
computer_control: scroll scroll_up scroll_down smooth_scroll get_mouse_pos move copy screenshot wait focus_window open_tab switch_tab next_tab prev_tab new_tab select_all escape home / click double_click right_click type smart_type open_and_type press hotkey drag paste clear_field close_tab undo redo save enter tab backspace delete
role_orchestrator: - mission
self_awareness: - analyze_code analyze_prompts analyze_conversations status report
self_edit: read_file list_files list_backups journal / edit_file append_file create_file restore_backup
self_improvement_loop: - scan list_suggestions list_applied report
undo: list stats / - undo
self_modify: - read_first status analyze self_improve proposals reject / / approve apply modify add_function add_import rollback
visual_click: / *
document_rag: index query agentic_query stats list ingest index_episodic compact_episodic index_vault / delete clear
game_companion: - analyze help
image_analyzer: - analyze compare
morning_brief: - brief weather news tasks
screen_vision: - describe find read
security_scanner: - status estado scan quick_scan rapido full_scan full completo scan_file scan_folder folder usb threats amenazas analyze analizar heuristic scan_usb check_threats list_quarantine quarantine_list cuarentena_lista / restore restaurar undo / quarantine cuarentena delete eliminar
vision_guardian: - enable disable status check_now analyze monitor
eris_guardian: - status scan stop journal propose updates / / monitor start fix
emotional_state: - status adjust
image_generation: - generate list get upscale variations batch gallery download / delete
personality: - status joke opinion save_opinion interest save_interest fact save_fact suggest react
self_map: *
data_connectors: huggingface wikidata github data_gov kaggle
knowledge_ingestor: ingest_file ingest_dir ingest_url ingest_text list_knowledge stats
agi_agent: plan status cancel history / / execute
agent_loop: - run plan status
htn_planner: - plan run status
file_editor: - read grep glob / write edit
multi_search: - search sources
code_validator: - validate status / fix
unattended_tasks: - list report reject / add start approve
run_checks: / *
code_graph: def callers callees importers tests outline affected explain path chain query god_nodes / build
skill_proposals: - list view reject / approve
parallel_agents: *
workflow_runner: - run list status save show example / delete
git_daily: - status diff log branch / commit sync
self_regression: - run status
self_extend: - status verify / implement register extend revert
dependency_manager: - scan / / install auto
tool_benchmark: - run status
context_read: - read notes all
context_update: - persona learn todo done status
memory_nudge: - now history suggest reflect
visual_expressions: - show update hide
send_sms: / *
sms_status: *
game_agent: - analyze look_around / play explore find navigate fight auto learn
shell_executor: - list_history info session_info session_reset clear / run run_cmd run_ps open win_r preview / elevated shell_execute
daily_health_report: - run status
agi_memory: - store recall consolidate status
agi_reasoning: - reason verify what_if status
agi_self_improve: - scan suggestions applied learn report status / apply
agi_world_model: - status snapshot note
ollama_status: *
tts_set_voice: - list_voices set_voice set_speed set_backend credits
voice_recognition: - verify status / enroll reset threshold
skill_manage: - list view validate / create edit patch delete sync
browser_control: go_to search new_tab scroll read_page go_back play_pause scan_results select_result / close_tab click_element mouse_click
file_controller: read list find grep glob info largest disk_usage journal create_folder / create_file write append edit move copy rename / delete
program_manager: - list search / run verify / install uninstall download
windows_settings: - audio status
youtube_video: - play play_direct play_url search
mcp_tool: status_standard list_standard servers discover list disconnect / call_standard call config shutdown / connect_standard
autonomous_learner: learn_topic detect_gaps auto_expand log_gap assess status
curiosity_engine: *
task_planner: - plan status
training_pipeline: - status learn lessons session_eval check prompt_check vision / heal
eris_update: - check status / / update rollback
api_server: - status list_keys log stats test stop / start revoke_key / create_key config
browser_extension: - status start stop tabs active_tab open_url navigate get_page screenshot_tab highlight / close_tab get_history search_history bookmarks execute_js
calendar_manager: - list today tomorrow week create update search reminders export status / delete
clipboard_manager: - list search get copy pin unpin snippet snippets export stats status / paste delete clear
data_encryption: - status list_encrypted hash_data verify encrypt / encrypt_file decrypt_file generate_key backup_keys / restore_keys decrypt
federated_learning: - status train predict patterns evaluate history export_model / import_model reset
flow_recorder: - list start stop save info status duplicate / play add_step edit delete
multi_user: - list create switch current info update preferences export stats / delete merge import
screenshot_history: - capture search list tag compare / delete
skill_marketplace: - search list info featured my_skills status rate / / install publish update remove
smart_notifications: - send schedule cancel list history clear mute unmute stats categories status
usage_analytics: - summary log report top_tools timeline errors goals session health export
voice_cloning_new: - compare analyze list status / train synthesize delete
auto_backup: - status backup history list start / config stop add_item remove_item
ci_cd: - status history git_status git_diff git_log lint typecheck / test all install_hooks
code_analyzer: - quick_scan full_scan ruff radon mypy bandit pylint pip_audit jscpd info / fix
dashboard_web: - stop status get_html save_html / start chat config
data_viz: - bar line pie scatter histogram table interactive status
docker_deploy: - status logs compose_status / init build run stop restart compose_up compose_down
i18n: - status set_language get_string add_string translate_batch languages
i18n_ui: - status set_language translate translate_batch languages missing import export
plugin_marketplace: - list search / / uninstall install
proactive_ia: - status add_task complete_task list_tasks add_reminder check_reminders suggest dismiss watch_file unwatch_file check_files analyze clear_completed export
voice_cloning_real: - speak voices set_voice set_rate set_pitch set_volume batch history status
voice_enhanced: - status profiles create_profile set_profile set_wake_word enable_wake disable_wake set_speed set_pitch set_language / delete_profile
web_scraper: - status fetch text links images extract metadata batch search js_render history
config_export: - status list diff validate / export delete backup / import restore
desktop_notifications: - send send_many pending cancel history clear_history settings set_settings status
plugin_loader: - list / unload / load reload
sandbox_execution: validate history status limits examples / - run_python run_js run_snippet
smart_cache: - status stats get set delete invalidate top cleanup clear
theme_manager: - list get set preview reset status
active_firewall: - status list scan log / block_ip block_port / unblock_ip unblock_port
alarm_manager: - set_alarm set_timer list cancel snooze
app_installer: - list / / install uninstall run
ask_user: *
audio_transcriber: - transcribe transcribe_mic list_models
auto_agent: - plan status cancel history / / execute
backup_system: - create list diff status / schedule / restore delete
browser_history: / - chrome edge bookmarks search export
calculator: *
code_generator: - generate list template / save / run
code_copilot: - languages new locate analyze knowledge / fix add structure organize rename
context_engine: - analyze get set update suggest history profile
context_menu: - status / install uninstall
credential_recovery: / / - scan browsers wifi wifi_detail windows_cred git cookies secrets all attempt
cybersecurity: - topics teach analyze tips / scan vuln
darkweb_monitor: - check add remove list
data_analyst: - analyze summary filter sort group compare chart pivot export
data_visualize: - chart list open status
disk_wiper: - info verify / / wipe_file wipe_folder wipe_free wipe_disk
document_generator: - create check_content working_doc convert
document_manager: open read view / edit
document_tool: - info read summary to_txt formats / write edit replace append
driver_manager: - list info / backup / restore
emo_core: - status history / reset
emotional_growth: - baselines consolidate feeling history prompt reflect relationship status / reset
eris_style: - status set_trato set_descripcion set_firma add_frase set_intentos set_flag
daily_digest: - today recent generate
camera_bus: - look photo see_on see_off off info
huggingface: - search_models search_datasets trending info_model info_dataset files / download
reverse_engineering: - help file_info info hashes strings cadenas hexdump hex dump entropy entropia pe pe_info peinfo disassemble disasm desensamblar search scan_dir buscar triage analizar / black_box probe
self_evolution: - status reflect lesson lessons goal experiences
english_teacher: - curriculum lesson exercise assess mistakes progress advance save_lesson
file_encryptor: - status / encrypt decrypt
file_manager: list search info create_dir open open_folder / move copy rename / delete
file_monitor: - recent snapshot changes search
fun_mode: - random joke fact trivia quote riddle
game_launcher: - scan_all list launch open_steam open_epic
habit_predictor: - predict learn stats
keylogger_detector: - scan processes hooks startup protect log
memory_rag: - store search recall stats / forget
music_player: - play now pause resume next previous stop seek play_file volume list shuffle show_card hide_card card_off
network_monitor: - status connections bandwidth interfaces dns ping traceroute suspicious
notification_center: - send schedule history
ocr_reader: - read_image read_screenshot read_from_screen read_url languages
openrouter_agent: *
osint_agent: - web email username domain ip breach full_report history
pc_control: volume_up volume_down volume_set mute unmute monitor_on monitor_off wifi_on wifi_status bluetooth_on bluetooth_status brightness_get brightness_set brightness_up brightness_down screenshot lock status subir_volumen bajar_volumen poner_volumen silenciar desilenciar encender_monitor apagar_monitor encender_wifi estado_wifi encender_bluetooth estado_bluetooth captura estado_brillo poner_brillo subir_brillo bajar_brillo bloquear estado / wifi_off bluetooth_off apagar_wifi apagar_bluetooth / shutdown apagar_pc restart reiniciar reboot poweroff halt sleep suspend suspender hibernate hibernar logout logoff cerrar_sesion
pdf_editor: - read merge split fill_form extract_images
pdf_manager: - read info merge split create watermark compress / encrypt
presentation_generator: - create list_templates
process_manager: - list memory cpu info / startup priority cleanup / kill killall terminate stop end
quick_actions: / / *
ransomware_shield: - status scan monitor log incidents incidentes lessons lecciones / stop whitelist undo resume reanudar / quarantine
real_time_tts: - speak stop pause resume speed voice queue status
reminders: - add list remove pause resume
research: - topic suggest auto status
save_everywhere: *
screen_recorder: *
screen_see: - see read_text find_cursor document_layout what_changed
search_background: *
security_shield: - scan threat ports firewall defender startups score alerts password_check / protect
self_heal: - scan_all scan_file health_report / auto_fix
self_healing_loop: - detect validate scan_all status / fix_file test rollback restart
self_protection: - status scan backup hash process threats protect log / heal restore
smart_browser: - search open extract_text extract_links screenshot history / click fill download
speaker_recognition: - status profiles identify compare analyze diarize record / enroll delete
spreadsheet_generator: - create list_templates
subagent_task: *
system_reader: - status top_processes disks network sensors deep advisory platform
task_scheduler: - add list pause resume remove
template_engine: - list generate create save preview
terminal_agent: - list_history info session_info session_reset clear / run run_cmd run_ps open win_r preview / elevated shell_execute
text_summarizer: - summarize tldr bullet_points shorten extract_keywords
usb_monitor: - list scan history alert / block unblock
video_analyzer: - watch info subtitles transcribe summarize research full local local_audio history
voice_clone: - profile samples quality list compare / switch delete train synthesize
web_jobs: - status next complete fail / start
web_navigation: navigate youtube search back forward refresh / close
webfetch: *
whatsapp_web: - open_chat search / send_message send_file
agent_task: - run status
ask_opencode: / / - ask
conversation_search: *
curiosity_fact: *
curiosity_fun: *
curiosity_joke: *
curiosity_trending: *
dashboard: - system eris all
db_knowledge: - add search topic list
db_memory: - store get search list / delete
db_tasks: - list add update done / delete
episodic_log: - add recent search
eris_ui_control: look show hide state log
full_training: - status lessons
learn_from_mistake: - add recent
learn_session: - add recent
meeting_transcriber: - transcribe read list
obsidian_note: - write read search daily link backlinks search_tags browse graph append update_fm open index wiki concepts / rename delete
play_direct: - play
plugin_manage: - list info / reload reload_one
predict_analyze: - analyze csv
res_monitor: - status top
res_protect: - check / / kill
save_memory: *
console_log: - read search errors stats path / clear
context7: - search docs
lsp_manager: - status diagnostics hover complete goto references stop
mcp_manager: - list tools disconnect / remove call / add connect
compaction: - status check compact
sleep_mode: - on off status
sms: status / - send
superpowers_activate: - on off status
superpowers_skill: *
task_queue: - add list run_next run_all remove clear stats
roadmap: - show plateau update init
emotional_core: - status feel trigger tastes person expectations / reset
observer: - status feel focus apps windows mirar ver mirar_leer leer mirar_ok vista glimpses summary resumen config / reset
code_guard: - status scan / reset / config fix fix_w
mission: - start plan explore read verify learn step status list resume close / edit
evolucion: - status health inventory learn log / / tick rectify sync evolve care autocare
diagnostico: - probar state logs config health reporte
auto_salud: - status check
fabrica: - listar detalle / usar_libreria crear_skill / reconciliar borrar crear_libreria crear_tool
procedimientos: - guardar listar buscar obtener usar / borrar
auto_fabrica: - estado / / scan
barreras: - abrir scan listar estado diagnosticar investigar planificar decidir verificar escalar cerrar anotar tick zona rechazar / usar / crear bucle aprobar
crecimiento: - estado maestra tabla dominio registrar actualizar ruta
rea: - estado doctor capacidades comandos evidencia analizar js go rust sqlite layout web decompilar abrir / mcp comando
server_forge: - estado health parar / crear levantar borrar
mcp_bridge: - estado / / bridge add_server
pro_contexto: - predict preload record status
prompt_ab: - create test record winner report list
edit_journal: - recent search stats log
token_saver: - compress status config
world_model: *
auto_mejora: - estado evaluar ciclo lecciones errores correcciones aprender registrar_error
sesiones: - reciente epilogo cerrar indice
ab_automated: - round active status
informe_semanal: - contar anio generar status
memoria: - status recall curar sesiones mundo auto_mejora informe task
connectivity: - status check set_offline set_online config
self_healing: - status health scan_all health_report learn errors learning / fix_syntax
autonomy: - status scan_errors next_topic learn_topic / full_cycle / install auto_repair
goal_setting: - status create list update evaluate auto_generate
learning_pipeline: - status research synthesize save auto_learn queue
resource_manager: - status disk_check / cleanup optimize
proactive_comms: - status check notify / broadcast
windows_service: - status stop / create_script start / install
identity_persistence: - status save / load restore
crash_recovery: - status check / restart
memory_consolidation: - status consolidate semantic episodic weekly
multilang_learning: - status detect translate learn
tool_creation: - status list / delete / create
contextual_awareness: - status time battery system processes
emotional_memory: - status record analyze predict
voice_profile: - status set list params
emotional_tone: - status map apply
natural_pauses: - status insert optimize
accent_personality: - status add personalize
voice_memory: - status remember consistent
docker_manager: - status containers images logs / compose_up compose_down build run stop remove
cicd_builder: - status list preview / generate custom
api_tester: - status health_check / request
api_doc_generator: - status generate_openapi generate_markdown
sql_executor: - status tables build_insert build_select / query
db_schema_visualizer: - status visualize
test_runner: - status discover / run
coverage_reporter: - status report / run
system_health: - status top_processes battery temperature
alert_rules: - status add list check remove
essence: - status report_status check_action values
lesson_applier: - status list read mark_applied inject
aprendizaje_errores: - status list search inject record / clear
cron_scheduler: - status add list remove
workflow_builder: - status create list / remove / execute
dep_vuln_scanner: - status scan_pip scan_npm scan_requirements
secret_scanner: - status scan scan_file
model_evaluator: - status evaluate benchmark history
prompt_optimizer: - status optimize analyze
docstring_generator: - status analyze scan_directory / generate
changelog_generator: - status generate since_tag
page_summarizer: - summarize_url summarize_text summarize_video search_and_summarize fetch_page fetch_transcript batch history
office_docs: - help excel_create excel_read word_create word_read pptx_create / excel_write
system_volume: - get set up down mute unmute toggle_mute devices set_device
screen_control: - brightness_get get brightness brightness_set set brightness_up brightness_down up down
wolfram_alpha: *
reflection: *
skill_recommender: *
progressive_context: *
tool_cache: - get stats clear
verification_layer: *
plan_adaptation: *
prompt_compressor: *
knowledge_distiller: *
agent_as_tool: *
batch_executor: *
cost_tracker: - record session daily status
error_recovery: - diagnose recover
metrics_dashboard: - summary tools format
intent_classifier: *
conversation_brancher: *
auto_documenter: - analyze changelog migrate
tool_dep_graph: - critical parallel deps
smart_retry: - execute classify
self_evolving_prompts: - learn rules suffix
semantic_deduplicator: - episodic semantic all
adaptive_temperature: *
task_tree: - decompose status mark_completed mark_failed
proactive_suggester: *
conversation_replayer: - list view tools
smart_file_organizer: - related orphans stats
context_optimizer: - budget optimize
backup_prioritizer: - prioritize stats mark
skill_creator: - detect suggest / create
error_pattern_db: - record solution find stats
session_debugger: - analyze compare report
capability_assessor: - score weak full record
feedback_learner: - record stats style report
self_explainer: - explain tool_choice error
meta_reasoner: - analyze quick
multi_agent: - run workflow status
learning_curriculum: - next complete progress focus
session_analytics: - patterns daily record
knowledge_verifier: - verify batch safe
resource_optimizer: - status suggest / clean optimize
dream_consolidator: - consolidate log
goal_tracker: - create update complete_st milestone active stalled next summary
anomaly_detector: - snapshot code logs sizes
confidence_scorer: - score batch batch_ev
mistake_learner: - record rule check related unresolved resolve analysis
context_bridge: - save resume link related complete_task answer_q
file_profiler: - file project
hud_terminal: - toggle start on open stop off close status info
rutinas_diarias: - inbox matutino plan metricas vault cierre todas
video_edit: create_project extract_clip apply_template add_captions export list_clips get_clip list_projects / delete_clip
video_clip_tool: create_clip_from_video batch_create_clips analyze_video list_clips get_clip_info / delete_clip
web_search: - search news images
rag_engine: - index search status stats recall recuerdos
browser_auto: - open screenshot scrape links close / click type evaluate
browser_cdp: - snapshot find navigate read status close / attach click_ax fill_ax evaluate
browser_unified: - navigate back forward reload text html links meta scroll hover wait screenshot pdf tabs play status / click fill type select check key js upload save clear_cookies
advanced_rag: - search invalidate stats
voice_biometrics: - identify profiles / enroll delete
proactive_monitor: - add list remove check alerts
email_manager: - count list read search folders / send
google_calendar: - today week upcoming create search / delete
task_manager: - add list move update overdue search stats / delete
home_assistant: - states lights media entities / switch climate notify service
screen_context: - capture ocr analyze region history
voice_cloning: - status voices speak / clone
code_sandbox: / *
translator: - translate languages batch
pdf_generator: - create from_markdown list info
rss_reader: - add list read remove check search
vault_passwords: generate / - init add list search delete / get export change_master
ssh_remote: - list_sessions disconnect / connect exec upload download
git_smart: - status diff log branches / auto_commit stash prune_merged
sql_manager: - status tables schema disconnect / connect query execute export
spotify_control: - status play pause next previous volume search queue devices playlist
eris_updater: - check changelog version history / / update rollback
memory_consolidator: - consolidate summary search backup / prune
habit_tracker: - add log list stats streak reminders export leaderboard / delete
chart_generator: - bar line pie scatter histogram compare list
voice_translator: - translate_speak translate_text detect_language speak_in
curar_memoria: - status record recall as_of changed_since sweep expire restore conflicts resolve policy snapshot
code_patcher: quick_scan full_scan review generate / fix
sandbox_python: validate history limits examples status / - run_python run_js run_snippet
skill_system: search list info my_skills list_plugins rate / unload_plugin / install update remove publish load_plugin reload_plugin
memory_system: store get search list / delete
workflow_engine: - create run list toggle logs / delete
auto_healer: - analyze error_journal suggest status / fix_imports auto_fix
image_generator: - generate from_url info history
clipboard_history: - read history search pin pinned unpin categories add stats / clear
finance_tracker: - add_transaction import_csv transactions summary categories budget chart subscriptions search export
multi_ai_hub: - status chat providers route benchmark fallback / config
file_organizer: - scan rules duplicates history stats / organize add_rule undo
knowledge_graph: - build query clusters central path orphan stats export visualize
test_generator: - scan suggestions / generate run coverage
email_calendar_deep: - inbox_summary unread_count smart_reply calendar_today followup_tracker
knowledge_graph_adv: - add_entity add_relation query search stats
multi_user_profiles: - current list switch create / delete
llm_router: - select registry stats
mcp_server: - status tools call / start
code_engineer: - read search backup_list / edit insert create multi_edit restore
codebase_explorer: - grep glob imports graph definitions references stats architecture map
devops_pipeline: - status git_status git_diff git_diff_staged git_log git_branch git_blame project_info / git_commit git_branch_create git_branch_switch git_merge git_stash git_stash_pop git_add git_reset run_tests run_command test_loop
refactoring_engine: - find_usages / rename bulk_rename move extract
neural_bridge: - status reflect associate momentum prompt
world_simulation: - status simulate predict add_entity modify_entity reset
emotional_rl: - status reward suggest patterns milestones
neuro_spheres: - status add connect strengthen query history nodes
chain_of_thought: - analyze status
multi_perspective: - analyze status
analogical_reasoning: - draw find status
hypothesis_generator: - generate test status
social_dynamics: - analyze intentions status
ethical_reasoning: - evaluate principles status
storytelling_engine: - create metaphor analogy status
teaching_optimizer: - optimize adapt status
debate_engine: - debate argument status
temporal_reasoning: - analyze sequence predict status
cognitive_modules: *
meta_cognition: - reflect process status
self_model: - assess capabilities limitations status
confidence_calibration: - evaluate calibrate status
contradiction_detection: - detect check status
assumption_detection: - identify challenge status
goal_management: - list prioritize track status
attention_management: - focus filter status
transfer_learning: - transfer adapt status
abstraction: - elevate concretize level status
principled_reasoning: - apply principles status
intellectual_humility: - evaluate admit seek_help status
creative_generation: - generate brainstorm innovate status
meta_communication: - analyze intent status
bias_detection: - scan check awareness status
hermes_web_search: - search news images
hermes_web_scraper: *
hermes_page_summarizer: *
hermes_data_analyzer: *
hermes_csv_processor: - read head columns describe filter
hermes_code_review: *
hermes_security_audit: *
browser_navigate: *
browser_search: *
stt_transcribe: - transcribe_file
desktop_companion: - hologram keep_awake draw head_pat / auto_start save_file
flow_image: - make save login status show hide
screen_clip: - start stop status
screen_mark: - mark clear
eris_body: - gesture mood walk stop look mirror show hide status
study_mode: - open explain quiz answer status stop
mini_games: - start move status score resign show
owner_facts: - list add forget change undo show on off
ai_notice: - status day on off
focus_mode: - start stop status quiet talk
screen_alert: - start list cancel
live_reactions: - listen watch_along toggle status react
call_mode: - status cover
pipecat_voice: - start stop
screen_companion: - analyze teach_controls get_controls stealth start_clip stop_clip save_clip
agent_bus: - list publish inbox
ast_analyze: - analyze list_functions list_classes list_imports
ast_edit: analyze / - edit add_import remove_import
file_api: read list grep glob info backups undo_list mkdir / write edit multi_edit insert move copy rename restore deshacer / delete
memory_unified: - status search store retrieve recent
permission_gate: - status check list_rules deny / / approve
permission_policy: - view ask deny untrust / / allow trust reset
shell_session: - history clear status / run cd env
task_engine: - list status
wayland_input: - status move screenshot / click right_click middle_click double_click drag type key combo press release
kde_connect: - list find ring ping notifications commands media_control status lock / pair unpair send_file send_text clipboard sms unlock execute
ocr_tool: - mark file screen region pdf langs
media_lab: - record stop_record info convert trim gif audio_record merge screenshot
git_autonomo: - status log diary / init add commit auto commit_diario
maintenance: - list status / run run_all add remove
agelix: - status help task
guardiana: - check supervise status help / repair
mentora: - learn search teach apply report help
cerebro: - estado sentir recordar pensar automatico expresar identidad marcar relacion percepción percepcion
expresion_eris: - perfil voz espontaneidad estilo
vida_interna: - diario bitacora ritual huella recuperar estado
relaciones: - registrar nota gusto trato listar
autoimagen: - ver cambiar sincronizar
intereses: - listar agregar estudiar
retrospectiva: - generar estado
ambiente: - estado poner generos
suenos: - ilustrar estado
caprichos: - listar agregar proximo avanzar cumplir inyecta
tiempo_interno: - estado feriados recordar aniversarios
festejos: - ver marcar festejar inyecta
bienestar: - estado registrar inyecta
cuadernos: - estado abrir estudiar anotar cerrar inyecta
despedidas: - cierre nota estado inyecta
todo_yo: - estado novedades registrar esencia
opencode_bridge: - status poll conocimiento estado_real sesion reply / / ab send setup
pentest_lab: - status report learn leccion escalada info snaps / setup start stop reset snap restore scan vuln exploit brute sniff
escalada: - estado registrar dominios
agente_sub: - listar iniciar plan proyectar mensaje resolver stats disponibles delegar ejecutar
file_system: - status list info find disk_usage / copy move / delete
network_manager: - ping dns_lookup list_interfaces interface_info wifi_status ip_info status
terminal_commands: - status info list_tools / exec
auto_corrector: record learn check suggest stats
pending_add: *
pending_list: *
pending_get: *
pending_delete: *
pending_resume: *
calendar_add: *
calendar_list: *
calendar_delete: / *
personality_traits: - status injection
eris_bar: - show close settings look size place pages hide_page add_page move_page notices notices_from notices_not_from notes note remove_note files add_file clear_files copied copy agenda mark_day jobs stop_job mic / to_phone
ask_gpt: - ask status cancel / work
use_program: guide guia ver list listar lista forget olvidar / - do learn
computer_use: / *
draw_picture: / *
shutdown_eris: / / *
"""

SAFE, ASK, HIGH, UNKNOWN = "safe", "ask", "high", "unknown"
NO_ACTION, ANY_ACTION = "-", "*"

# Tools whose action also comes under another name, in the order their code reads them.
_ACTION_NAMES = {
    "document_tool": ("action", "accion"),
    "huggingface": ("action", "accion"),
    "pc_control": ("action", "command"),
    "data_viz": ("action", "chart_type"),
    "essence": ("action", "a"),
}


def _parse(table: str) -> dict[str, dict[str, str]]:
    known: dict[str, dict[str, str]] = {}
    for line in table.strip().splitlines():
        tool, _, groups = line.partition(":")
        if tool in known:
            raise ValueError(f"known_actions: {tool} appears twice")
        actions: dict[str, str] = {}
        for level, group in zip((SAFE, ASK, HIGH), groups.split("/"), strict=False):
            for action in group.split():
                if action in actions:
                    raise ValueError(f"known_actions: {tool} {action} appears twice")
                actions[action] = level
        known[tool] = actions
    return known


KNOWN = _parse(_TABLE)


def action_of(tool: str, params: dict) -> str:
    """The action this call asks for, as the tool will read it; "" when it names none."""
    for key in _ACTION_NAMES.get(tool, ("action",)):
        value = params.get(key)
        if value:
            return str(value).strip().lower()
    return ""


def level_of(tool: str, params: dict) -> str:
    """``safe``, ``ask``, ``high`` or, for whatever is not in the table, ``unknown``."""
    actions = KNOWN.get(tool)
    if not actions:
        return UNKNOWN
    if ANY_ACTION in actions:
        return actions[ANY_ACTION]
    return actions.get(action_of(tool, params).replace(" ", "_") or NO_ACTION, UNKNOWN)
