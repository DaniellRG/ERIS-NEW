"""
core/video/templates.py — Plantillas de video para redes sociales en ERIS.

Modelo: OpenJarvis/OpenJarvis (SupoClip, AutoClip, ShortsFlow).

Proporciona plantillas predefinidas para diferentes plataformas de redes sociales:
- TikTok: 9:16 vertical, subtítulos animados, efectos rápidos
- Instagram Reels: 9:16 vertical, transiciones suaves
- YouTube Shorts: 9:16 vertical, subtítulos claros
- TikTok/Reels/Shorts: Formato vertical optimizado

Uso típico:
    from core.video.templates import TemplateManager, VideoTemplate
    manager = TemplateManager()
    template = manager.get_template("tiktok_vertical")
    editor.apply_template(clip, template)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class VideoTemplate:
    """
    Plantilla de video para redes sociales.

    Define los parámetros de visualización y estilo para diferentes plataformas.
    """

    template_id: str
    name: str
    description: str
    width: int
    height: int
    aspect_ratio: str  # "9:16", "16:9", "1:1", etc.
    font_name: str
    font_size: int
    font_color: str
    outline_color: str
    outline_width: int
    position: str  # "top", "bottom", "center"
    margin_v: int
    max_duration: int  # Duración máxima en segundos
    max_clips: int  # Número máximo de clips por proyecto
    features: List[str] = field(default_factory=list)  # Características soportadas
    metadata: Dict[str, Any] = field(default_factory=dict)


class TemplateManager:
    """
    Gestor de plantillas de video para redes sociales.

    Permite registrar, obtener y aplicar plantillas predefinidas para
    diferentes plataformas de redes sociales.

    Uso típico:
        from core.video.templates import TemplateManager
        manager = TemplateManager()
        template = manager.get_template("tiktok_vertical")
    """

    def __init__(self) -> None:
        self._templates: Dict[str, VideoTemplate] = {}
        self._register_default_templates()

    def _register_default_templates(self) -> None:
        """Registra las plantillas predeterminadas de ERIS."""

        # TikTok - Video vertical 9:16 con subtítulos animados
        self.register_template(
            VideoTemplate(
                template_id="tiktok_vertical",
                name="TikTok Vertical",
                description="Formato vertical 9:16 para TikTok con subtítulos animados",
                width=1080,
                height=1920,
                aspect_ratio="9:16",
                font_name="Arial",
                font_size=28,
                font_color="#FFFFFF",
                outline_color="#000000",
                outline_width=3,
                position="bottom",
                margin_v=100,
                max_duration=60,
                max_clips=10,
                features=[
                    "face_tracking",
                    "word_sync_captions",
                    "hook_title",
                    "transitions",
                    "hashtags",
                ],
            )
        )

        # Instagram Reels - Video vertical 9:16 con estilo elegante
        self.register_template(
            VideoTemplate(
                template_id="instagram_reels",
                name="Instagram Reels",
                description="Formato vertical 9:16 para Instagram Reels con estilo elegante",
                width=1080,
                height=1920,
                aspect_ratio="9:16",
                font_name="Helvetica",
                font_size=26,
                font_color="#FFFFFF",
                outline_color="#000000",
                outline_width=2,
                position="bottom",
                margin_v=120,
                max_duration=90,
                max_clips=15,
                features=[
                    "face_tracking",
                    "word_sync_captions",
                    "transitions",
                    "hashtags",
                ],
            )
        )

        # YouTube Shorts - Video vertical 9:16 con subtítulos claros
        self.register_template(
            VideoTemplate(
                template_id="youtube_shorts",
                name="YouTube Shorts",
                description="Formato vertical 9:16 para YouTube Shorts con subtítulos claros",
                width=1080,
                height=1920,
                aspect_ratio="9:16",
                font_name="Arial",
                font_size=30,
                font_color="#FFFFFF",
                outline_color="#000000",
                outline_width=3,
                position="bottom",
                margin_v=80,
                max_duration=60,
                max_clips=10,
                features=[
                    "face_tracking",
                    "word_sync_captions",
                    "hook_title",
                    "transitions",
                    "hashtags",
                ],
            )
        )

        # Facebook Stories - Video vertical 9:16
        self.register_template(
            VideoTemplate(
                template_id="facebook_stories",
                name="Facebook Stories",
                description="Formato vertical 9:16 para Facebook Stories",
                width=1080,
                height=1920,
                aspect_ratio="9:16",
                font_name="Arial",
                font_size=28,
                font_color="#FFFFFF",
                outline_color="#000000",
                outline_width=3,
                position="bottom",
                margin_v=100,
                max_duration=30,
                max_clips=5,
                features=[
                    "face_tracking",
                    "word_sync_captions",
                    "transitions",
                ],
            )
        )

        # LinkedIn Video - Video cuadrado 1:1 o vertical 9:16
        self.register_template(
            VideoTemplate(
                template_id="linkedin_video",
                name="LinkedIn Video",
                description="Formato cuadrado o vertical para LinkedIn",
                width=1080,
                height=1080,
                aspect_ratio="1:1",
                font_name="Helvetica",
                font_size=24,
                font_color="#FFFFFF",
                outline_color="#000000",
                outline_width=2,
                position="center",
                margin_v=100,
                max_duration=120,
                max_clips=20,
                features=[
                    "face_tracking",
                    "word_sync_captions",
                    "transitions",
                    "hashtags",
                ],
            )
        )

        # TikTok Trends - Formato vertical con efectos de tendencia
        self.register_template(
            VideoTemplate(
                template_id="tiktok_trends",
                name="TikTok Trends",
                description="Formato vertical 9:16 con efectos de tendencia para TikTok",
                width=1080,
                height=1920,
                aspect_ratio="9:16",
                font_name="Arial",
                font_size=32,
                font_color="#FFFFFF",
                outline_color="#FF0000",
                outline_width=4,
                position="center",
                margin_v=80,
                max_duration=60,
                max_clips=10,
                features=[
                    "face_tracking",
                    "word_sync_captions",
                    "hook_title",
                    "transitions",
                    "trending_effects",
                ],
            )
        )

    def register_template(self, template: VideoTemplate) -> None:
        """Registra una plantilla en el gestor."""
        self._templates[template.template_id] = template

    def get_template(self, template_id: str) -> Optional[VideoTemplate]:
        """Devuelve una plantilla por su ID."""
        return self._templates.get(template_id)

    def list_templates(self) -> List[VideoTemplate]:
        """Devuelve todas las plantillas registradas."""
        return list(self._templates.values())

    def apply_template(self, template_id: str, clip: Any) -> None:
        """
        Aplica una plantilla a un clip de video.

        Parámetros:
            template_id: ID de la plantilla a aplicar
            clip: Objeto Clip al que aplicar la plantilla
        """
        template = self.get_template(template_id)
        if not template:
            raise ValueError(f"Plantilla no encontrada: {template_id}")

        # Aplicar configuración de la plantilla al clip
        clip.template = template.template_id
        if template.width and template.height:
            clip.width = template.width
            clip.height = template.height

        # Guardar configuración de plantilla en metadatos
        clip.metadata["template"] = template.template_id
        clip.metadata["template_name"] = template.name
        clip.metadata["template_config"] = {
            "width": template.width,
            "height": template.height,
            "font_name": template.font_name,
            "font_size": template.font_size,
            "font_color": template.font_color,
            "outline_color": template.outline_color,
            "outline_width": template.outline_width,
            "position": template.position,
            "margin_v": template.margin_v,
        }

    def get_template_names(self) -> List[str]:
        """Devuelve los nombres de todas las plantillas registradas."""
        return list(self._templates.keys())

    def get_templates_by_feature(self, feature: str) -> List[VideoTemplate]:
        """Devuelve todas las plantillas que soporta una característica específica."""
        return [
            template
            for template in self._templates.values()
            if feature in template.features
        ]


__all__ = ["VideoTemplate", "TemplateManager"]
