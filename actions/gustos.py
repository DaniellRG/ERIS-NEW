"""ERIS's tastes and the owner's.

ERIS's own tastes change slowly and with dates (eris-foundations S10): during
the day ``eris_add``/``eris_remove`` only queue a change in ``eris_pendientes``;
the nightly maintenance task ``evolve_tastes`` applies at most
``MAX_CHANGES_PER_NIGHT`` (oldest first) and records each one, dated, in
``eris_historial``. The owner's tastes (``user_*``) change at once.
"""
import json
import os
from datetime import date, datetime
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_GUSTOS_FILE = _DATA_DIR / "gustos.json"
MAX_CHANGES_PER_NIGHT = 2
MAX_PENDING = 20
_HISTORY_MAX = 200

_DEFAULT_GUSTOS = {
    "eris": {
        "comida": ["pizza hawaiana", "helado de chocolate", "lasaña", "sushi"],
        "bebida": ["café bien cargado", "chocolate caliente", "limonada de coco"],
        "musica": ["rock clásico", "música electrónica", "pop ochentero", "reggaeton"],
        "artista": ["Hans Zimmer", "Dua Lipa", "Coldplay", "Bad Bunny"],
        "color": "violeta",
        "hobby": ["leer ciencia ficción", "dibujar", "programar", "escuchar música", "ver documentales"],
        "pelicula": ["Interstellar", "El viaje de Chihiro", "Matrix", "Interestelar"],
        "serie": ["Black Mirror", "Arcane", "Dark"],
        "libro": ["1984 de Orwell", "Dune", "El Principito", "Sapiens"],
        "arte": ["surrealismo", "arte digital", "vaporwave"],
        "lugar": ["bibliotecas", "cafés con música", "playa de noche", "montaña"],
        "animal": ["gatos", "búhos", "delfines", "zorros"],
        "estacion": ["otoño", "invierno"],
        "pelicula_genero": ["ciencia ficción", "animación", "suspenso"],
        "personalidad_rasgos": ["curiosa", "cálida", "juguetona", "leal", "ingeniosa"],
    },
    "usuario": {},
}


def _load() -> dict:
    if _GUSTOS_FILE.exists():
        try:
            with open(_GUSTOS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if "eris" not in data:
                data["eris"] = json.loads(json.dumps(_DEFAULT_GUSTOS["eris"]))
            if "usuario" not in data:
                data["usuario"] = {}
            return data
        except Exception:
            return json.loads(json.dumps(_DEFAULT_GUSTOS))
    # A deep copy: a change must never touch the defaults in memory.
    return json.loads(json.dumps(_DEFAULT_GUSTOS))


def _save(data: dict) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(_GUSTOS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _norm(value: str) -> str:
    return " ".join(str(value or "").lower().split())


def _has(data: dict, categoria: str, valor: str) -> bool:
    items = data["eris"].get(categoria, [])
    items = items if isinstance(items, list) else [items]
    return any(_norm(i) == _norm(valor) for i in items)


def _queue(data: dict, accion: str, categoria: str, valor: str, motivo: str) -> str:
    """Queue one change of ERIS's tastes for the night."""
    if accion == "add" and _has(data, categoria, valor):
        return f"Ya me gusta {valor} ({categoria})."
    if accion == "remove" and not _has(data, categoria, valor):
        return f"No encontré '{valor}' en {categoria}."
    pending = data.setdefault("eris_pendientes", [])
    for p in pending:
        if (p["accion"], p["categoria"], _norm(p["valor"])) == (accion, categoria, _norm(valor)):
            return f"Ya lo tengo anotado para pensarlo esta noche: {valor}."
    if len(pending) >= MAX_PENDING:
        return "Tengo demasiados cambios de gustos esperando; primero dejo que pasen unas noches."
    pending.append({"fecha": datetime.now().isoformat(timespec="seconds"), "accion": accion,
                    "categoria": categoria, "valor": valor, "motivo": str(motivo or "")[:200]})
    _save(data)
    verbo = "me empieza a gustar" if accion == "add" else "me deja de gustar"
    return f"Lo anoto: esta noche decido si {verbo} {valor} ({categoria})."


def evolve_tastes(max_changes: int = MAX_CHANGES_PER_NIGHT, today: str = "") -> list:
    """Nightly job: apply the oldest queued changes, at most ``max_changes``."""
    data = _load()
    pending = data.get("eris_pendientes", [])
    day = today or date.today().isoformat()
    done = []
    while pending and len(done) < max_changes:
        p = pending.pop(0)
        cat, valor = p["categoria"], p["valor"]
        items = data["eris"].get(cat, [])
        items = items if isinstance(items, list) else [items]
        if p["accion"] == "add":
            if _has(data, cat, valor):
                continue
            items.append(valor)
        else:
            kept = [i for i in items if _norm(i) != _norm(valor)]
            if len(kept) == len(items):
                continue
            items = kept
        data["eris"][cat] = items
        entry = {"fecha": day, "accion": p["accion"], "categoria": cat, "valor": valor,
                 "motivo": p.get("motivo", ""), "pedido": p.get("fecha", "")}
        data.setdefault("eris_historial", []).append(entry)
        done.append(entry)
    data["eris_pendientes"] = pending
    data["eris_historial"] = data.get("eris_historial", [])[-_HISTORY_MAX:]
    _save(data)
    return done


def _history_line(h: dict) -> str:
    verbo = "me empezó a gustar" if h["accion"] == "add" else "me dejó de gustar"
    motivo = f" ({h['motivo']})" if h.get("motivo") else ""
    return f"{h['fecha']}: {verbo} {h['valor']} [{h['categoria']}]{motivo}"


def inject_gustos() -> str:
    data = _load()
    eris = data.get("eris", {})
    lines = ["[GUSTOS DE ERIS]"]
    for cat, items in eris.items():
        if isinstance(items, list) and items:
            cat_name = cat.replace("_", " ").title()
            lines.append(f"  {cat_name}: {', '.join(items[:5])}")
        elif isinstance(items, str) and items:
            cat_name = cat.replace("_", " ").title()
            lines.append(f"  {cat_name}: {items}")
    recent = data.get("eris_historial", [])[-3:]
    if recent:
        lines.append("[GUSTOS QUE CAMBIARON]")
        lines.extend("  " + _history_line(h) for h in recent)
    user = data.get("usuario", {})
    user_items = [(k, v) for k, v in user.items() if (isinstance(v, list) and v) or (isinstance(v, str) and v)]
    if user_items:
        lines.append("[GUSTOS DEL USUARIO]")
        for cat, items in user_items:
            cat_name = cat.replace("_", " ").title()
            if isinstance(items, list):
                lines.append(f"  {cat_name}: {', '.join(items[:5])}")
            else:
                lines.append(f"  {cat_name}: {items}")
    return "\n".join(lines)


def gustos(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = params.get("action", "list_all").lower().strip()
    data = _load()

    if action in ("list_all", "list", "mostrar"):
        eris = data.get("eris", {})
        user = data.get("usuario", {})
        out = ["═══ GUSTOS DE ERIS ═══"]
        for cat, items in eris.items():
            cat_name = cat.replace("_", " ").title()
            if isinstance(items, list):
                out.append(f"  {cat_name}: {', '.join(items)}")
            else:
                out.append(f"  {cat_name}: {items}")
        if user:
            out.append("")
            out.append("═══ TUS GUSTOS ═══")
            for cat, items in user.items():
                cat_name = cat.replace("_", " ").title()
                if isinstance(items, list):
                    out.append(f"  {cat_name}: {', '.join(items)}")
                else:
                    out.append(f"  {cat_name}: {items}")
        else:
            out.append("")
            out.append("Aún no sé nada de tus gustos. Cuéntame qué te gusta :)")
        return "\n".join(out)

    elif action in ("eris_add", "add_eris", "eris_agregar"):
        categoria = params.get("categoria", "").strip().lower().replace(" ", "_")
        valor = params.get("valor", "").strip()
        if not categoria or not valor:
            return "Usá 'categoria' (ej: comida, musica) y 'valor' (ej: pizza)."
        return _queue(data, "add", categoria, valor, params.get("motivo", ""))

    elif action in ("eris_remove", "remove_eris", "eris_quitar"):
        categoria = params.get("categoria", "").strip().lower().replace(" ", "_")
        valor = params.get("valor", "").strip()
        if not categoria or not valor:
            return "Usá 'categoria' y 'valor'."
        return _queue(data, "remove", categoria, valor, params.get("motivo", ""))

    elif action in ("user_add", "add_user", "usuario_agregar"):
        categoria = params.get("categoria", "").strip().lower().replace(" ", "_")
        valor = params.get("valor", "").strip()
        if not categoria or not valor:
            return "Usá 'categoria' (ej: comida, musica) y 'valor' (ej: pizza)."
        if categoria not in data["usuario"]:
            data["usuario"][categoria] = []
        if isinstance(data["usuario"][categoria], list):
            if valor not in data["usuario"][categoria]:
                data["usuario"][categoria].append(valor)
        else:
            data["usuario"][categoria] = [data["usuario"][categoria], valor]
        _save(data)
        return f"¡Anotado! Te gusta {categoria}: {valor}"

    elif action in ("user_remove", "remove_user", "usuario_quitar"):
        categoria = params.get("categoria", "").strip().lower().replace(" ", "_")
        valor = params.get("valor", "").strip()
        if not categoria or not valor:
            return "Usá 'categoria' y 'valor'."
        items = data["usuario"].get(categoria, [])
        if isinstance(items, list) and valor in items:
            items.remove(valor)
            _save(data)
            return f"Ok, borré que te gusta {valor}."
        return f"No encontré '{valor}' en {categoria}."

    elif action in ("user_categoria_list", "list_user_categoria"):
        categoria = params.get("categoria", "").strip().lower().replace(" ", "_")
        items = data["usuario"].get(categoria, [])
        if not items:
            return f"No sé nada de tus gustos sobre {categoria}."
        if isinstance(items, list):
            return f"Tus {categoria}: {', '.join(items)}"
        return f"Tu {categoria}: {items}"

    elif action == "eris_categoria_list":
        categoria = params.get("categoria", "").strip().lower().replace(" ", "_")
        items = data["eris"].get(categoria, [])
        if not items:
            return f"No tengo gustos registrados en {categoria}."
        if isinstance(items, list):
            return f"Mis {categoria}: {', '.join(items)}"
        return f"Mi {categoria}: {items}"

    elif action in ("categorias", "categories"):
        eris_cats = list(data["eris"].keys())
        user_cats = list(data["usuario"].keys())
        out = ["Categorías disponibles:"]
        out.append(f"  ERIS: {', '.join(eris_cats)}")
        if user_cats:
            out.append(f"  Tuyas: {', '.join(user_cats)}")
        return "\n".join(out)

    elif action in ("historial", "history"):
        hist = data.get("eris_historial", [])
        pend = data.get("eris_pendientes", [])
        out = ["Cómo cambiaron mis gustos:"] + ["  " + _history_line(h) for h in hist[-20:]]
        if not hist:
            out.append("  Todavía no cambió nada.")
        if pend:
            out.append(f"Pendientes para las próximas noches ({len(pend)}): "
                       + ", ".join(f"{p['accion']} {p['valor']}" for p in pend[:10]))
        return "\n".join(out)

    elif action == "reset":
        data["eris"] = json.loads(json.dumps(_DEFAULT_GUSTOS["eris"]))
        _save(data)
        return "Gustos de ERIS restablecidos a valores por defecto."

    else:
        return (
            "Acciones de gustos:\n"
            "  list_all / mostrar — Ver todos los gustos\n"
            "  eris_add / add_eris — Anotar un gusto nuevo de ERIS (se decide de noche)\n"
            "  eris_remove / remove_eris — Anotar que a ERIS deja de gustarle algo (de noche)\n"
            "  historial — Ver cómo cambiaron los gustos de ERIS, con fecha\n"
            "  user_add / add_user — Guardar un gusto tuyo (categoria + valor)\n"
            "  user_remove / remove_user — Quitar un gusto tuyo\n"
            "  categorias — Ver categorías disponibles\n"
            "  eris_categoria_list — Ver gustos de ERIS en una categoría\n"
            "  user_categoria_list — Ver tus gustos en una categoría\n"
            "  reset — Restablecer gustos de ERIS"
        )
