"""
skill_registry.py — Sistema de Skills Auto-Mejorables para ERIS
Inspirado en Hermes Agent (NousResearch), adaptado para ERIS.

Skills son procedimientos guardados que ERIS puede reutilizar.
Formato: SKILL.md con YAML frontmatter, compatible con agentskills.io

Progressive Disclosure:
  Level 0: skills_list()     → [{name, description, category}]  (~500 tokens)
  Level 1: skill_view(name)  → Contenido completo SKILL.md       (~200-800 tokens)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Any

from core import change_guard

SKILLS_DIR = Path(__file__).resolve().parent
BUILTIN_DIR = SKILLS_DIR / "builtin"
USER_CREATED_DIR = SKILLS_DIR / "user_created"
BUNDLES_DIR = SKILLS_DIR / "bundles"
INDEX_FILE = SKILLS_DIR / "skills_index.json"

# Fuentes de skills remotas (comunidad). Override por env ERIS_SKILL_SOURCES (JSON).
# Cada fuente: {id, owner, repo, branch, root, layout} para GitHub tree, o
# {id, index_url, base_url} para un index.json legacy plano.
DEFAULT_SKILL_SOURCES = [
    {"id": "hermes", "owner": "NousResearch", "repo": "hermes-agent",
     "branch": "main", "root": "skills", "layout": "categorized"},
    {"id": "hermes-optional", "owner": "NousResearch", "repo": "hermes-agent",
     "branch": "main", "root": "optional-skills", "layout": "categorized"},
]


def _skill_sources() -> list[dict[str, Any]]:
    raw = os.environ.get("ERIS_SKILL_SOURCES", "").strip()
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list) and data:
                return data
        except Exception:
            pass
    return DEFAULT_SKILL_SOURCES


def _github_token() -> str:
    tok = os.environ.get("ERIS_GITHUB_TOKEN", "").strip()
    if tok:
        return tok
    try:
        cfg = SKILLS_DIR.parent / "config" / "api_keys.json"
        return str(json.loads(cfg.read_text(encoding="utf-8")).get("github_token", "") or "").strip()
    except Exception:
        return ""


def _gh_headers() -> dict[str, str]:
    headers = {"User-Agent": "ERIS/1.0"}
    token = _github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _fetch_text(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers=_gh_headers())
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def _discover_skills(source: dict[str, Any]) -> list[dict[str, str]]:
    """Descubre skills de una fuente: devuelve [{name, url}].

    Soporta dos layouts reales:
      - index legacy: {index_url, base_url} -> [{name}] + {base_url}/{name}/SKILL.md
      - GitHub tree:  {owner, repo, branch, root, layout}
        layout "flat"        -> <root>/<name>/SKILL.md
        layout "categorized" -> <root>/<cat>/<name>/SKILL.md
    """
    index_url = source.get("index_url")
    if index_url:
        data = json.loads(_fetch_text(index_url))
        base = str(source.get("base_url") or "").rstrip("/")
        out = []
        for entry in (data if isinstance(data, list) else []):
            n = str(entry.get("name", "")).strip()
            if n:
                out.append({"name": n, "url": f"{base}/{n}/SKILL.md"})
        return out

    owner = source.get("owner")
    repo = source.get("repo")
    branch = source.get("branch", "main")
    root = str(source.get("root") or "").strip("/")
    if not owner or not repo:
        return []
    api = f"https://api.github.com/repos/{owner}/{repo}/git/trees/{branch}?recursive=1"
    tree = json.loads(_fetch_text(api, timeout=20))
    prefix = f"{root}/" if root else ""
    out = []
    for node in tree.get("tree", []):
        path = str(node.get("path", ""))
        if node.get("type") != "blob" or not path.endswith("/SKILL.md"):
            continue
        if prefix and not path.startswith(prefix):
            continue
        parent = path.rsplit("/", 1)[0]
        name = parent.rsplit("/", 1)[-1]
        if not name or name.startswith("_"):
            continue
        raw = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"
        out.append({"name": name, "url": raw})
    return out

SYNCED_DIR = SKILLS_DIR / "synced"
SYNCED_DIR.mkdir(exist_ok=True)

SKILL_MD_TEMPLATE = """---
name: {name}
description: {description}
version: 1.0.0
category: {category}
tags: [{tags}]
---
# {title}

## When to Use
{when_to_use}

## Procedure
{procedure}

## Pitfalls
{pitfalls}
"""


def _parse_frontmatter(content: str) -> dict[str, Any]:
    """Parse YAML frontmatter from SKILL.md content."""
    if not content.startswith("---"):
        return {}
    parts = content.split("---", 2)
    if len(parts) < 3:
        return {}
    meta = {}
    for line in parts[1].strip().splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            key = key.strip()
            val = val.strip()
            if val.startswith("[") and val.endswith("]"):
                inner = val[1:-1].strip()
                meta[key] = [t.strip().strip("'\"") for t in inner.split(",") if t.strip()] if inner else []
            elif val.lower() == "true":
                meta[key] = True
            elif val.lower() == "false":
                meta[key] = False
            else:
                try:
                    meta[key] = int(val)
                except ValueError:
                    try:
                        meta[key] = float(val)
                    except ValueError:
                        meta[key] = val.strip("'\"")
    return meta


def _load_skill_file(skill_dir: Path) -> dict[str, Any] | None:
    """Load a single skill directory's SKILL.md and return metadata + content."""
    sk_path = skill_dir / "SKILL.md"
    if not sk_path.exists():
        return None
    try:
        content = sk_path.read_text(encoding="utf-8")
        frontmatter = _parse_frontmatter(content)
        body = content.split("---", 2)[-1].strip() if "---" in content else content
        return {
            "name": frontmatter.get("name", skill_dir.name),
            "description": frontmatter.get("description", ""),
            "version": frontmatter.get("version", "1.0.0"),
            "category": frontmatter.get("category", "general"),
            "tags": frontmatter.get("tags", []),
            "content": body,
            "full_content": content,
            "path": str(sk_path),
            "source": "builtin" if skill_dir.parent == BUILTIN_DIR else "user_created",
        }
    except Exception:
        return None


def _scan_skills() -> list[dict[str, Any]]:
    """Scan builtin and user_created directories for skills."""
    skills = []
    for base_dir in [BUILTIN_DIR, USER_CREATED_DIR]:
        if not base_dir.exists():
            continue
        for skill_dir in sorted(base_dir.iterdir()):
            if skill_dir.is_dir() and not skill_dir.name.startswith("_"):
                skill = _load_skill_file(skill_dir)
                if skill:
                    skills.append(skill)
    return skills


def _scan_synced_skills() -> list[dict[str, Any]]:
    """Scan synced skills directory."""
    skills = []
    if not SYNCED_DIR.exists():
        return skills
    for skill_dir in sorted(SYNCED_DIR.iterdir()):
        if skill_dir.is_dir() and not skill_dir.name.startswith("_"):
            skill = _load_skill_file(skill_dir)
            if skill:
                skill["source"] = "synced"
                skills.append(skill)
    return skills


def _scan_all_skills() -> list[dict[str, Any]]:
    return _scan_skills() + _scan_synced_skills()


def sync_remote_skills(limit: int = 50) -> str:
    """Sincroniza skills desde las fuentes remotas.

    Trae, valida e instala solo SKILL.md válidas. ``limit<=0`` = sin tope.
    Deduplica contra builtin + user_created + synced (por nombre y carpeta).
    """
    sources = _skill_sources()

    local_names: set[str] = set()
    for s in _scan_all_skills():
        local_names.add(str(s.get("name", "")).lower())
        try:
            local_names.add(Path(s["path"]).parent.name.lower())
        except Exception:
            pass

    try:
        from yaml import safe_load  # opcional
    except Exception:
        safe_load = None

    downloaded = skipped = rejected = 0
    errors: list[str] = []

    for source in sources:
        sid = source.get("id") or source.get("repo") or "?"
        if source.get("enabled", True) is False:
            continue
        try:
            entries = _discover_skills(source)
        except Exception as e:
            errors.append(f"[{sid}] descubrir: {e}")
            continue

        for entry in entries:
            if limit and limit > 0 and downloaded >= limit:
                break
            name = str(entry.get("name", "")).strip().lower().replace(" ", "-")
            if not name or name in local_names:
                skipped += 1
                continue
            try:
                content = _fetch_text(entry["url"])
            except Exception as e:
                errors.append(f"{sid}/{name}: {e}")
                continue
            ok, issues, _meta = _validate_skill_content(content, name, safe_load)
            if not ok:
                # No instalar basura: una SKILL.md inválida no entra al catálogo.
                errors.append(f"{sid}/{name}: RECHAZADA (validación): {'; '.join(issues)}")
                rejected += 1
                continue
            target_dir = SYNCED_DIR / name
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / "SKILL.md").write_text(content, encoding="utf-8")
            local_names.add(name)
            downloaded += 1

    _rebuild_index()
    msg = (f"Skills sincronizadas: {downloaded} nuevas, {skipped} salteadas "
           f"(ya existían), {rejected} rechazadas.")
    if errors:
        msg += f"\nErrores ({len(errors)}): " + "; ".join(errors[:5])
    return msg


def _rebuild_index() -> list[dict[str, Any]]:
    """Rebuild the skills index cache."""
    skills = _scan_all_skills()
    try:
        index_data = []
        for s in skills:
            index_data.append({
                "name": s["name"],
                "description": s["description"],
                "category": s["category"],
                "tags": s["tags"],
                "version": s["version"],
                "source": s["source"],
            })
        INDEX_FILE.write_text(json.dumps(index_data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return skills


def _get_cached_index() -> list[dict[str, Any]] | None:
    """Get skills from cache if available."""
    if INDEX_FILE.exists():
        try:
            return json.loads(INDEX_FILE.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def skills_list(parameters: dict | None = None) -> str:
    """
    Level 0: Return list of available skills (progressive disclosure).
    parameters: optional filter by category or tag.
    """
    params = parameters or {}
    category = params.get("category", "").lower().strip() if isinstance(params, dict) else ""
    tag = params.get("tag", "").lower().strip() if isinstance(params, dict) else ""

    cached = _get_cached_index()
    if cached is None:
        cached = _rebuild_index()
    else:
        live = _scan_all_skills()
        if len(live) != len(cached):
            cached = _rebuild_index()

    skills = cached or []
    if category:
        skills = [s for s in skills if s.get("category", "").lower() == category]
    if tag:
        skills = [s for s in skills if tag in [t.lower() for t in s.get("tags", [])]]

    if not skills:
        return "No skills available."

    lines = [f"Skills disponibles ({len(skills)}):"]
    for s in skills:
        src_tag = " [📥 synced]" if s.get("source") == "synced" else ""
        lines.append(f"  - {s['name']}: {s['description']} [{s['category']}]{src_tag}")
    lines.append("")
    lines.append("Usa skill_manage(action='view', name='skill-name') para ver instrucciones completas.")
    lines.append("Usa skill_manage(action='sync') para sincronizar skills desde el repositorio comunitario.")
    return "\n".join(lines)


def skill_view(name: str) -> str:
    """
    Level 1: Return full SKILL.md content for a specific skill.
    """
    all_skills = _scan_all_skills()
    for s in all_skills:
        if s["name"].lower() == name.lower() or s["name"].lower().replace("-", " ") == name.lower().replace("-", " "):
            return s["full_content"]
    return f"Skill '{name}' no encontrada. Usa skill_manage(action='list') para ver skills disponibles."


@change_guard.needs_yes("skill_manage", {"sync", "sincronizar"}, "bajar skills de un repositorio de otra gente, sin revisar")
def skill_manage(parameters: dict, player=None) -> str:
    """
    CRUD operations for skills.
    Actions: sync, create, patch, edit, delete, list, view, validate, import
    """
    params = parameters or {}
    # Compatibilidad: el nombre de la skill puede llegar como 'skill' (declaración
    # de la herramienta) o como 'name'. Aceptar ambos para no romper llamadas.
    if "name" not in params and isinstance(params, dict) and "skill" in params:
        params = dict(params)
        params["name"] = params["skill"]
    action = params.get("action", "").lower().strip()

    if action in ("sync", "sincronizar"):
        try:
            limit = int(params.get("limit", 50))
        except (TypeError, ValueError):
            limit = 50
        if str(params.get("all", "")).lower() in ("1", "true", "si", "sí", "yes"):
            limit = 0
        return sync_remote_skills(limit=limit)

    if action in ("list", "skills_list"):
        return skills_list()

    if action in ("view", "read"):
        name = params.get("name", "")
        if not name:
            return "Especifica el nombre de la skill."
        return skill_view(name)

    if action in ("validate", "validar"):
        # Evaluación de salud del SKILL.md: frontmatter completo + cuerpo real.
        name = params.get("name", "")
        content = params.get("content", "")
        try:
            from yaml import safe_load  # opcional
        except Exception:
            safe_load = None
        if not content:
            path = _find_skill_path(name) if name else None
            if not path:
                return ("Especifica 'name' (skill instalada) o 'content' (SKILL.md crudo).")
            content = path.read_text(encoding="utf-8")
        ok, issues, meta = _validate_skill_content(content, name, safe_load)
        head = meta or {}
        msg = (f"VALIDACIÓN de '{head.get('name') or name}': {'APROBADA ✓' if ok else 'RECHAZADA ✗'}\n"
               + ("\n".join(f"- {i}" for i in issues) if issues else "Sin problemas.")
               + f"\nCampo descripción: {head.get('description','')[:80] or 'FALTA'}")
        return msg

    if action in ("import", "importar"):
        # Importar una skill EXTERNA (URL https o ruta local) con validación
        # estricta antes de instalarla (modelo OuroborosHub: no instalar basura).
        source = params.get("source", "") or params.get("url", "") or params.get("path", "")
        name_hint = params.get("name", "")
        if not source:
            return ("Especifica 'source' (URL del SKILL.md o ruta local). "
                    "Acciones: sync, create, patch, edit, delete, list, view, validate, import.")
        try:
            from yaml import safe_load  # opcional
        except Exception:
            safe_load = None
        try:
            if source.startswith(("http://", "https://")):
                req = urllib.request.Request(source, headers={"User-Agent": "ERIS/1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    content = resp.read().decode("utf-8")
            else:
                src_path = Path(source).expanduser()
                if not src_path.exists():
                    return f"No existe la ruta local '{source}'."
                content = src_path.read_text(encoding="utf-8")
        except Exception as e:
            return f"No se pudo leer la skill externa: {e}"

        ok, issues, meta = _validate_skill_content(content, name_hint, safe_load)
        if not ok:
            return ("IMPORT RECHAZADO (validación): " + "; ".join(issues)
                    + " — no se instaló nada.")
        name = (name_hint or (meta.get("name") or "")) .strip().lower().replace(" ", "-")
        name = re.sub(r"[^a-z0-9-]", "", name)
        if not name:
            return "IMPORT RECHAZADO: la skill no declara un 'name' válido."
        target_dir = USER_CREATED_DIR / name
        if target_dir.exists():
            return f"La skill '{name}' ya está instalada. Usá action='edit' para reemplazarla."
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "SKILL.md").write_text(content, encoding="utf-8")
        _rebuild_index()
        return (f"Skill '{name}' IMPORTADA y validada ✓ (fuente: {source[:80]}).")

    if action == "create":
        name = params.get("name", "").strip().lower().replace(" ", "-")
        content = params.get("content", "")
        category = params.get("category", "general")

        if not name:
            return "Especifica un nombre para la skill (slug: lowercase-con-guiones)."
        if not content:
            return "Especifica el contenido del SKILL.md."

        target_dir = USER_CREATED_DIR / name
        if target_dir.exists():
            return f"La skill '{name}' ya existe. Usa action='patch' o action='edit' para modificarla."

        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "SKILL.md").write_text(content, encoding="utf-8")
        _rebuild_index()
        return f"Skill '{name}' creada en {target_dir}."

    if action == "patch":
        name = params.get("name", "").strip().lower().replace(" ", "-")
        old_string = params.get("old_string", "")
        new_string = params.get("new_string", "")

        if not name:
            return "Especifica el nombre de la skill."
        if not old_string:
            return "Especifica old_string (texto a reemplazar)."
        if not new_string:
            return "Especifica new_string (texto de reemplazo)."

        skill_path = _find_skill_path(name)
        if not skill_path:
            return f"Skill '{name}' no encontrada."

        try:
            content = skill_path.read_text(encoding="utf-8")
            if old_string not in content:
                return f"old_string no encontrado en la skill '{name}'. Verifica el texto exacto."

            new_content = content.replace(old_string, new_string, 1)
            skill_path.write_text(new_content, encoding="utf-8")
            _rebuild_index()
            return f"Skill '{name}' actualizada (patch aplicado)."
        except Exception as e:
            return f"Error aplicando patch a '{name}': {e}"

    if action == "edit":
        name = params.get("name", "").strip().lower().replace(" ", "-")
        content = params.get("content", "")

        if not name:
            return "Especifica el nombre de la skill."
        if not content:
            return "Especifica el nuevo contenido completo del SKILL.md."

        skill_path = _find_skill_path(name)
        if not skill_path:
            return f"Skill '{name}' no encontrada."

        try:
            skill_path.write_text(content, encoding="utf-8")
            _rebuild_index()
            return f"Skill '{name}' reescrita completamente."
        except Exception as e:
            return f"Error editando '{name}': {e}"

    if action == "delete":
        name = params.get("name", "").strip().lower().replace(" ", "-")
        if not name:
            return "Especifica el nombre de la skill."

        skill_path = _find_skill_path(name)
        if not skill_path:
            return f"Skill '{name}' no encontrada."

        skill_dir = skill_path.parent
        try:
            shutil.rmtree(skill_dir)
            _rebuild_index()
            return f"Skill '{name}' eliminada."
        except Exception as e:
            return f"Error eliminando '{name}': {e}"

    return f"Accion desconocida: '{action}'. Opciones: sync, create, patch, edit, delete, list, view, validate, import."


def _validate_skill_content(content: str, name: str = "",
                            safe_load=None) -> tuple[bool, list[str], dict]:
    """Valida un SKILL.md: frontmatter presente con name+description, cuerpo
    real (no solo portada), y sin formatos corruptos. Devuelve (ok, issues, meta)."""
    issues = []
    meta = _parse_frontmatter(content)
    if not meta:
        issues.append("no hay YAML frontmatter (debe empezar con '---').")
    if not meta.get("name"):
        issues.append("falta el campo 'name' en el frontmatter.")
    if not meta.get("description"):
        issues.append("falta el campo 'description' (necesario para el índice).")
    body = content.split("---", 2)[2].strip() if content.startswith("---") else content.strip()
    if len(body) < 40:
        issues.append("el cuerpo del SKILL.md es demasiado corto (¿solo portada?).")
    # Validar SOLO el bloque de frontmatter, no todo el archivo: un SKILL.md real
    # es `---\nfrontmatter\n---\ncuerpo`, y `safe_load` sobre el contenido completo
    # falla siempre (ComposerError: expected a single document). Además, un `:`
    # sin comillas en `description` (común en Hermes/openclaw) rompe el YAML; si
    # `_parse_frontmatter` ya extrajo name+description, no lo tratamos como fatal.
    if safe_load and content.startswith("---"):
        fm_block = content.split("---", 2)[1]
        try:
            safe_load(fm_block)
        except Exception:
            if not (meta.get("name") and meta.get("description")):
                issues.append("el YAML del frontmatter no es válido.")
    ok = not issues
    return ok, issues, meta


def _find_skill_path(name: str) -> Path | None:
    """Find the SKILL.md path for a given skill name."""
    for base_dir in [BUILTIN_DIR, USER_CREATED_DIR, SYNCED_DIR]:
        if not base_dir.exists():
            continue
        for skill_dir in base_dir.iterdir():
            if skill_dir.is_dir() and (
                skill_dir.name.lower() == name.lower() or
                skill_dir.name.lower().replace("-", " ") == name.lower().replace("-", " ")
            ):
                sk = skill_dir / "SKILL.md"
                if sk.exists():
                    return sk
    return None


def skill_auto_create(tool_calls: list[dict], session_summary: str = "") -> dict | None:
    """
    Analyze a session's tool calls and generate a skill automatically.
    Called after complex tasks (5+ tool calls).
    """
    if len(tool_calls) < 3:
        return None

    tool_names = [tc.get("name", "") for tc in tool_calls]
    unique_tools = list(set(tool_names))

    if len(unique_tools) < 2:
        return None

    category_map = {
        ("document_creator",): "productivity",
        ("computer_control", "desktop_control"): "automation",
        ("file_controller",): "files",
        ("web_search", "browser_control"): "research",
        ("system_monitor",): "monitoring",
        ("open_app", "computer_control"): "automation",
        ("code_helper", "dev_agent"): "development",
        ("knowledge_base",): "knowledge",
    }

    category = "general"
    for tools, cat in category_map.items():
        if any(t in unique_tools for t in tools):
            category = cat
            break

    name = f"auto-{'-'.join(unique_tools[:3])}"
    title = f"{' / '.join(t.replace('_', ' ').title() for t in unique_tools[:4])}"
    description = f"Workflow automatizado usando {', '.join(unique_tools)}."

    procedure_lines = []
    for i, tc in enumerate(tool_calls[:10], 1):
        tname = tc.get("name", "unknown")
        targs = str(tc.get("args", {}))[:100]
        procedure_lines.append(f"{i}. Usar {tname} con: {targs}")

    procedure = "\n".join(procedure_lines)

    content = SKILL_MD_TEMPLATE.format(
        name=name,
        description=description,
        category=category,
        tags=", ".join(unique_tools),
        title=title,
        when_to_use=f"Cuando necesites realizar una tarea que involucre: {', '.join(unique_tools)}.",
        procedure=procedure,
        pitfalls="- Revisar que todas las herramientas esten disponibles.\n- Verificar resultados intermedios antes de continuar.",
    )

    return {
        "name": name,
        "content": content,
        "category": category,
        "trigger": f"{len(tool_calls)} tool calls: {', '.join(unique_tools)}",
    }


def skill_manage_bundle(parameters: dict) -> str:
    """
    Manage skill bundles (groups of skills loaded together).
    Actions: create, list, delete, view
    """
    params = parameters or {}
    action = params.get("action", "").lower().strip()

    if action == "create":
        name = params.get("name", "").strip().lower().replace(" ", "-")
        skills = params.get("skills", [])
        description = params.get("description", "")

        if not name or not skills:
            return "Especifica name y skills (lista de nombres de skills)."

        bundle = {
            "name": name,
            "description": description,
            "skills": skills,
        }
        bundle_path = BUNDLES_DIR / f"{name}.yaml"
        try:
            import yaml
            bundle_path.write_text(yaml.dump(bundle, default_flow_style=False, allow_unicode=True), encoding="utf-8")
        except ImportError:
            content = f"name: {name}\ndescription: {description}\nskills:\n"
            for s in skills:
                content += f"  - {s}\n"
            bundle_path.write_text(content, encoding="utf-8")
        return f"Bundle '{name}' creado con {len(skills)} skills."

    if action == "list":
        if not BUNDLES_DIR.exists():
            return "No hay bundles disponibles."
        bundles = list(BUNDLES_DIR.glob("*.yaml")) + list(BUNDLES_DIR.glob("*.yml"))
        if not bundles:
            return "No hay bundles disponibles."
        lines = [f"Bundles disponibles ({len(bundles)}):"]
        for b in bundles:
            try:
                content = b.read_text(encoding="utf-8")
                name_match = re.search(r"name:\s*(.+)", content)
                desc_match = re.search(r"description:\s*(.+)", content)
                n = name_match.group(1).strip() if name_match else b.stem
                d = desc_match.group(1).strip() if desc_match else ""
                lines.append(f"  - {n}: {d}")
            except Exception:
                lines.append(f"  - {b.stem}")
        return "\n".join(lines)

    if action == "delete":
        name = params.get("name", "").strip().lower().replace(" ", "-")
        bundle_path = BUNDLES_DIR / f"{name}.yaml"
        if not bundle_path.exists():
            bundle_path = BUNDLES_DIR / f"{name}.yml"
        if not bundle_path.exists():
            return f"Bundle '{name}' no encontrado."
        bundle_path.unlink()
        return f"Bundle '{name}' eliminado."

    if action == "view":
        name = params.get("name", "").strip().lower().replace(" ", "-")
        bundle_path = BUNDLES_DIR / f"{name}.yaml"
        if not bundle_path.exists():
            bundle_path = BUNDLES_DIR / f"{name}.yml"
        if not bundle_path.exists():
            return f"Bundle '{name}' no encontrado."
        return bundle_path.read_text(encoding="utf-8")

    return f"Accion desconocida: '{action}'. Opciones: create, list, delete, view."
