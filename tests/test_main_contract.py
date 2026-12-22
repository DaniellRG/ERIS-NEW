"""T4 safety net: moving code out of main.py must keep every name reachable from ``main``.

The lists are the names ``main.py`` defined before the move (2026-12-20). A slice that
moves code to ``core/runtime/`` re-exports it from ``main`` so these keep passing.
"""
import importlib

import pytest

MODULE_NAMES = (
    'ErisLive', 'HW_CONTEXT_TEXT', 'HW_PROFILE', '_AUTO_CONT_COOLDOWN_S', '_AUTO_CONT_DONE_MARKER',
    '_AUTO_CONT_INTENT_MARKERS', '_AUTO_CONT_MAX_STEPS', '_AUTO_CONT_TASK_VERBS', '_CTRL_RE',
    '_END_CONVERSATION_PHRASES', '_EXEC_STEMS', '_GATE_WAKE_PHRASES', '_GATE_WAKE_PHRASES_MULTI',
    '_QUERY_CUES', '_QUERY_STARTS', '_SELF_IMPROV_INTERVAL', '_SELF_IMPROV_LAST',
    '_SELF_IMPROV_LOCK', '_STORE_EPISODE_CAP', '_STORE_EPISODE_COUNT', '_STORE_EPISODE_DAY',
    '_STORE_EPISODE_LOCK', '_TOOL_RESULT_MAX_CHARS', '_WAKE_BUFFER_SECONDS', '_WAKE_CONVO_TIMEOUT',
    '_WAKE_SILENCE_RUN_SECONDS', '_WAKE_SPEECH_THRESHOLD', '_WAKE_VAD_THRESHOLD',
    '_build_agent_router', '_claim_single_instance', '_clean_transcript', '_edit_distance',
    '_generate_daily_digest', '_gpu_info', '_has_wake_word', '_is_name_variation',
    '_looks_like_action_request', '_looks_like_domain_query', '_normalize_name',
    '_run_post_session_tasks', '_run_self_improvement', '_single_instance_handle',
    '_store_episode', '_warnings_watchdog', '_ws_broadcast_audio', 'eye_tracking', 'main',
    'micro_movement', 'routine_gamify', 'task_simplify',
)

ERISLIVE_METHODS = (
    '__init__', '_announce', '_apply_config', '_arm_auto_continue', '_auto_fabrica_loop',
    '_build_config', '_cascade_accept', '_cascade_barge_in_enabled', '_cascade_hush',
    '_cascade_interrupt', '_cascade_respond', '_cascade_speak', '_cascade_transcriber',
    '_cascade_voice_enabled', '_chat_hist_path', '_close_wake_gate', '_code_guard_loop',
    '_code_guard_tick', '_derive_inner_thought', '_drain_audio_queue', '_execute_tool',
    '_fallback_chat', '_fire_phrase_triggers', '_fold_dropped', '_gemini_chat_sync',
    '_gemini_get_response', '_guard_say', '_init_vosk', '_inject_chat_text', '_inject_routine',
    '_inject_text', '_is_end_conversation', '_listen_audio', '_make_clone_speaker',
    '_maybe_push_auto_continue', '_observer_line', '_on_mode_change', '_on_offline_response',
    '_on_stop_pressed', '_on_text_command', '_open_wake_gate', '_persist_chat_history',
    '_play_audio', '_proactive_loop', '_proactive_observation', '_proactive_reminders',
    '_process_audio_file', '_process_document_file', '_process_image_file', '_put_audio_chunk',
    '_receive_audio', '_remember', '_resample_out_audio', '_resilient_health_loop',
    '_restore_chat_history', '_routines_check_due', '_routines_loop', '_run_agent_handoff',
    '_run_autonomy_cycle', '_run_cascade_voice', '_run_cognitive_cycle', '_send_realtime',
    '_sub_agents_loop', '_tts_backend_works', '_voice_resilient_fallback', '_watch_reconnect',
    'run', 'run_agentic_task', 'run_agentic_task_async', 'set_speaking', 'speak', 'speak_error',
)


@pytest.fixture(scope="module")
def main_module():
    # Lazy: importing main at collection time loads custom tools into the registry.
    return importlib.import_module("main")


@pytest.mark.parametrize("name", MODULE_NAMES)
def test_main_still_exposes(main_module, name):
    assert hasattr(main_module, name), f"main.{name} disappeared"


@pytest.mark.parametrize("name", ERISLIVE_METHODS)
def test_erislive_still_has(main_module, name):
    assert hasattr(main_module.ErisLive, name), f"ErisLive.{name} disappeared"


def test_server_mode_audio_hook_reaches_the_moved_live_audio_player():
    # main_server.py streams played audio to the web client through this hook; the
    # player that reads it moved to core/runtime/live_audio.py.
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "main_server.py").read_text(encoding="utf-8")
    assert "_live_audio._ws_broadcast_audio = _broadcast_audio_sync" in src
    import core.runtime.live_audio as live_audio
    assert hasattr(live_audio, "_ws_broadcast_audio")


def test_moved_code_still_finds_memory_data_and_config_at_the_repo_root():
    # Code moved from main.py built paths from its own file; in core/runtime/ that
    # must climb two folders to reach the same memory/, data/ and config/.
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for f in (root / "core" / "runtime").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        assert "(__file__).resolve().parent /" not in src, f.name
        if "(__file__).resolve().parents[2] /" in src:
            assert f.resolve().parents[2] == root
