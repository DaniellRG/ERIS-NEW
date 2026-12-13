"""
code_engineer_file_editor.py — Tool creada por Eris en runtime.

Auto-fábrica ERIS: ejecuta la secuencia repetida code_engineer|file_editor (x5) y reporta el resultado de cada paso.
Creada: 2026-10-24 07:07
"""
import json


def code_engineer_file_editor_tool(parameters=None, player=None):
    params = parameters or {}
    action = str(params.get('action') or 'status').lower().strip()
    if action == 'status':
        return json.dumps({'tool': 'code_engineer_file_editor', 'status': 'activa'}, ensure_ascii=False)
    if action == 'run':
        return run_code_engineer_file_editor(params)

    return json.dumps({'tool': 'code_engineer_file_editor', 'action': action, 'status': 'ok'}, ensure_ascii=False)



def run_code_engineer_file_editor(params: dict):
    """Ejecuta la secuencia completa"""
    try:
        import json as _j
    except Exception:
        _j = None
    from core.agent_architecture import _run_tool as _rt, _tool_outcome as _to
    pasos = ["code_engineer", "file_editor"]
    reporte = []
    for i, nombre_tool in enumerate(pasos, 1):
        try:
            r = _rt(nombre_tool, {})
            estado = _to(str(r))
            if isinstance(r, (dict, list)) and _j:
                try:
                    r = _j.dumps(r, default=str)[:200]
                except Exception:
                    r = str(r)[:200]
            reporte.append({'paso': i, 'tool': nombre_tool, 'estado': estado, 'info': str(r)[:200]})
        except Exception as e:
            reporte.append({'paso': i, 'tool': nombre_tool, 'estado': 'error', 'info': str(e)[:150]})
    return {'proceso': 'secuencia auto', 'patron': 'code_engineer|file_editor', 'pasos': reporte}
