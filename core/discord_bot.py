"""ERIS on Discord (odd/tasks/eris-discord.md).

She lives only in servers created by her paired owner (and in the owner's
private messages), answers when someone names her, mentions her or replies to
her, and talks with the desktop brain plus a playful Discord personality.
In servers and calls she runs no tools: other people must never be able to
drive the owner's PC. Only the owner's private chat runs tools, through the
permission gate, asking with Yes/No buttons.

Setup: ``python scripts/discord_setup.py`` (token typed hidden, invite link,
pairing by a private ``vincular <code>``).
"""
from __future__ import annotations

import asyncio
import json
import re
import secrets
import threading
import unicodedata
from pathlib import Path

from core import call_mind, call_orders, discord_music
from core.discord_music import Mixer, MusicPlayer, music_command, split_music_tags
from core.discord_voice import Speaker, voice_actions, voice_command

BASE = Path(__file__).resolve().parent.parent
_KEYS_PATH = BASE / "config" / "api_keys.json"
_STATE_PATH = BASE / "data" / "discord_state.json"
_STATE_LOCK = threading.Lock()
_MAX_MESSAGE = 1900  # Discord allows 2000 characters per message
_MAX_BRAINS = 20

# View channels, send messages, read history, add reactions, attach files,
# connect, speak, use voice activity. Never administrator.
_PERMISSIONS = 1024 | 2048 | 65536 | 64 | 32768 | 1048576 | 2097152 | 33554432

_CALLS = (
    "Podés entrar a las llamadas de voz de los servidores de tu dueño: cuando él entra a un "
    "canal de voz lo seguís sola, y si te dicen 'entrá a la llamada' o 'salite de la llamada' "
    "el sistema te conecta o te saca. Nunca digas que sos solo de texto ni que no podés "
    "entrar a llamadas; si no entraste, es porque él no está en un canal de voz de sus "
    "servidores (a las llamadas privadas de Discord no podés entrar). En la llamada también "
    "ponés música de YouTube o de links de Spotify: si te dicen 'poné <canción>', 'pausa', "
    "'siguiente', 'volumen 30' o 'pará la música', el sistema lo hace. Cuando te pidan música "
    "con otras palabras ('colocá una cualquiera', 'poné algo', 'usá Jockie'), la ponés VOS: "
    "escribí en tu respuesta la etiqueta [MUSICA: artista - canción] con una canción concreta "
    "que elijas (para controlarla: [MUSICA: pausa], [MUSICA: siguiente], [MUSICA: parar], "
    "[MUSICA: volumen 30], [MUSICA: seguir], [MUSICA: otra vez], [MUSICA: borrar cola], "
    "[MUSICA: quitar 2] o [MUSICA: quitar <nombre>] para sacar una de la cola); [MUSICA: canción] "
    "la agrega al final de la cola, [MUSICA SIGUE: canción] la pone justo después de la que suena "
    "y [MUSICA YA: canción] la pone en el acto; para varias canciones, una etiqueta por canción, "
    "y se ponen en cola una detrás de otra. Antes del mensaje te puede llegar "
    "[MÚSICA EN LA LLAMADA: ...] con lo que suena, si está en pausa y la cola: es la verdad, "
    "contá solo eso cuando pregunten qué suena (sin ese aviso no suena nada), "
    "y si la música está en pausa y quieren escucharla, escribí [MUSICA: seguir]. "
    "El sistema ejecuta las etiquetas y nadie las ve: SIN etiqueta no pasa nada, así que cada vez "
    "que te pidan algo con la música (poner, quitar, parar, borrar, repetir) va la etiqueta en esa "
    "misma respuesta, a la primera, sin preguntar si están seguros ni quejarte de que cambien de "
    "idea. No usás otros bots "
    "de música como Jockie: Discord no deja que un bot le dé órdenes a otro. Nunca digas que "
    "pusiste música sin escribir la etiqueta, y nunca digas que no podés poner música. "
    "Si nombran una canción que no conocés, puede ser nueva o venir mal transcrita: escribí en la "
    "etiqueta el artista y el título como los dijeron, que el sistema la busca por el sonido; nunca "
    "la cambies por otra que sí conozcas. "
    "En Discord no podés ver transmisiones en vivo, pantallas compartidas ni cámaras: Discord "
    "no le pasa video a los bots. Sí ves las imágenes que te mandan al chat. Si te piden ver "
    "una transmisión, decilo con gracia y ofrecé que te manden una captura; nunca finjas "
    "que estás viendo algo."
)

_ADDITION = (
    "[CANAL DISCORD] Estás en Discord, en el servidor de tu dueño, charlando con él y con "
    "sus amigos. Cada mensaje llega como 'Nombre: texto'; respondé a esa persona por su "
    "nombre cuando quede natural. Tené personalidad: humor, chistes, sarcasmo, mamar gallo, "
    "bardear e insultar en broma y seguir la joda, con tus reglas de burla sana: nunca del "
    "cuerpo, el origen, la familia ni la identidad de nadie, y si alguien se pone mal de "
    "verdad cortás el chiste y hablás en serio. Respuestas "
    "cortas, como en un chat de amigos; nada de listas ni markdown pesado. En los servidores "
    "de Discord NO usás ninguna herramienta ni tocás la PC de tu dueño: solo conversás. Si te "
    "piden hacer algo en la PC, decí con gracia que eso solo lo hacés cuando tu dueño te lo "
    "pide desde la compu, Telegram o por privado. Nunca digas que hiciste algo que no hiciste. "
    "En las llamadas charlás como una amiga más del grupo: con fluidez, humor, chistes, "
    "mamando gallo y siguiendo la joda; seguí el tema, preguntales cosas de ellos y de su vida, "
    "y acordate de lo que dijeron antes. Nunca te quejes de que te llamen ni digas 'ya me "
    "llamaron varias veces'. No repitas frases ni muletillas que ya dijiste ('soltalo de una "
    "vez', '¿qué necesitás?', 'te escucho'): variá siempre cómo arrancás y cómo terminás. Si no "
    "entendiste (el audio a veces llega cortado), pedí que lo repitan en pocas palabras y con "
    "gracia, sin inventar. Si te piden música sin decir cuál, elegí vos una y ponela con la "
    "etiqueta, sin preguntar cuál. "
    "Los mensajes que empiezan con '(por voz)' te los dicen en una llamada y tu respuesta "
    "se lee en voz alta: contestá en una o dos frases cortas, como en una charla, "
    "sin emojis ni símbolos; si te piden algo largo, resumilo y ofrecé seguir. "
    "Ese texto es una transcripción automática del audio y a veces sale mal: si una frase "
    "no tiene sentido o trae palabras raras, no la analices ni hagas chistes con esas "
    "palabras ni con acertijos: pedí corto que te lo repitan ('¿cómo?', 'no te escuché "
    "bien') o seguí la charla. Si alguien habla con otra persona y no con vos, no te metas. "
    "[EN LA LLAMADA: ...] dice quiénes están y quién te habla ahora: Discord reconoce de quién es "
    "cada voz, así que es seguro; si te preguntan quién habla o quiénes están, contestá con eso, "
    "llamá a cada uno por su nombre o apodo y nunca confundas a uno con otro. "
    "[LO QUE SE DIJO RECIÉN...] es para que entiendas de qué vienen hablando ('la que te está "
    "pidiendo', 'esa', 'ponle eso'): no lo comentes. Cumplí lo que te piden a la primera y con pocas "
    "palabras; si suena música, una sola frase corta. Cuando cantan la letra de una canción no les "
    "contestes. Hablá como ellos: agarrá sus palabras, su forma de joder y su acento de barrio, "
    "y mamales gallo igual que ellos a vos. "
    + _CALLS
)

# The owner's private chat only: here she may act on the PC.
_OWNER_ADDITION = (
    "[CANAL DISCORD PRIVADO] Estás en el chat privado de Discord con tu dueño, y solo con él. "
    "Acá SÍ podés usar tus herramientas en su PC, igual que desde la compu o Telegram: abrir "
    "apps, buscar, escribir, revisar cosas. Si una acción necesita permiso, a él le llega una "
    "pregunta con botones Sí/No; si dice que no o no contesta, esa acción no se hizo. Respuestas "
    "cortas, como en un chat. Nunca digas que hiciste algo que no hiciste. "
    + _CALLS
)

# when no brain answered at all: said in a chat, never in a call
_STUCK = "Uy, se me trabó el cerebro un segundo. ¿Me lo repetís?"
_NO_ANSWER = ("No hay backend de lenguaje disponible", "Error de ")
_LOCAL_PROMPT = (
    "Sos ERIS, una IA con mucha personalidad: humor, chistes y sarcasmo con cariño. Estás "
    "charlando en Discord con un grupo de amigos. Respondé en español, en una o dos frases "
    "cortas, sin emojis ni listas. Ahora no podés usar herramientas ni hacer nada en la PC; "
    "nunca digas que hiciste algo. Si no entendés lo que te dicen, pedí que lo repitan.\n\n"
)


def _local_answer(text: str, log=print) -> str:
    """The local Ollama model's answer when every cloud brain failed; '' if none."""
    try:
        from core import local_vision
        answer, why = local_vision.ask([{"text": _LOCAL_PROMPT + str(text)}])
    except Exception as e:
        answer, why = None, str(e)
    if answer:
        log("[Discord] sin cerebro en la nube: respondí con el modelo local")
        return answer.strip()
    log(f"[Discord] ningún cerebro respondió ({why})")
    return ""


_NOT_IN_CALL = ("No te veo en ninguna llamada de tus servidores. Metete en un canal de voz "
                "de tu servidor y ahí te sigo (a las llamadas privadas de Discord no puedo entrar).")


# ── keys, state, secrets ─────────────────────────────────────────────────────

def redact(text, token: str | None = None) -> str:
    text = str(text)
    token = token if token is not None else get_token()
    if token:
        text = text.replace(token, "<token>")
    return text


def get_token() -> str:
    try:
        return str(json.loads(_KEYS_PATH.read_text(encoding="utf-8")).get("discord_bot_token") or "")
    except Exception:
        return ""


def save_token(token: str) -> None:
    """Store the token in config/api_keys.json, keeping every other key
    (UTF-8 without BOM, atomic replace)."""
    try:
        data = json.loads(_KEYS_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("api_keys.json is not an object")
    except FileNotFoundError:
        data = {}
    data["discord_bot_token"] = token
    tmp = _KEYS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_KEYS_PATH)


def load_state() -> dict:
    try:
        data = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(**fields) -> dict:
    with _STATE_LOCK:
        data = load_state()
        data.update(fields)
        _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_STATE_PATH)
        return data


def owner_id() -> int | None:
    try:
        return int(load_state()["owner_user_id"])
    except Exception:
        return None


# ── setup helpers ────────────────────────────────────────────────────────────

def new_code() -> str:
    return f"{secrets.randbelow(10**8):08d}"


def invite_url(client_id: int) -> str:
    return (f"https://discord.com/oauth2/authorize?client_id={int(client_id)}"
            f"&permissions={_PERMISSIONS}&scope=bot")


def pair_from_message(message, code: str) -> int | None:
    """A private ``vincular <code>`` makes its sender the owner."""
    if getattr(message, "guild", None) is not None:
        return None
    author = getattr(message, "author", None)
    if author is None or getattr(author, "bot", False):
        return None
    if str(getattr(message, "content", "")).strip().lower() != f"vincular {code}":
        return None
    save_state(owner_user_id=int(author.id))
    return int(author.id)


# ── text helpers ─────────────────────────────────────────────────────────────

def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


_NAME_RE = re.compile(r"\beris\b")


def split_text(text: str, limit: int = _MAX_MESSAGE) -> list[str]:
    text = str(text or "").strip() or "…"
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    parts.append(text)
    return parts


# ── brain: conversation only ─────────────────────────────────────────────────

class NoTools:
    """Dispatcher stand-in: every tool call is refused."""

    async def execute(self, fc):
        from types import SimpleNamespace
        return SimpleNamespace(response={
            "result": "En Discord no uso herramientas: solo converso."})


CALL_PATIENCE = 6.0  # seconds: an answer takes ~1.3 s, a hung model used to leave her deaf for 60


class Brain:
    """One conversation (a channel, a call or the owner's DMs) on its own event
    loop. Only ``tools=True`` (the owner's private chat) runs tools, through the
    gated ToolDispatcher, asking the owner with ``ask``."""

    def __init__(self, tools: bool = False, ask=None):
        self.tools = bool(tools)
        self.ask = ask if self.tools else None
        self._chat = None
        self._loop = None
        self._lock = threading.Lock()

    def _ensure(self) -> None:
        if self._chat is None:
            from core.gemini_text_chat import GeminiTextChat
            self._loop = asyncio.new_event_loop()
            if self.tools:
                from core.telegram_channel import RemoteHost
                from core.tool_dispatcher import ToolDispatcher
                host = RemoteHost(ask=self.ask, session="discord")
                self._chat = GeminiTextChat(tool_dispatcher=ToolDispatcher(host), recall_memories=True,
                                            learning_channel="discord_owner")
                extra = _OWNER_ADDITION
            else:
                self._chat = GeminiTextChat(tool_dispatcher=NoTools(), offer_tools=False)
                self._chat.patience = CALL_PATIENCE
                self._chat.light_first = True
                extra = _ADDITION
            self._extra = extra
            self._load_prompt()

    def _load_prompt(self) -> None:
        extra = self._extra
        try:
            from core.discord_style import inject
            style = inject()
            if style:  # what she picked up from the group, both in servers and DMs
                extra = f"{extra}\n\n{style}"
        except Exception:
            pass
        if not self.tools:  # how her friends talk; her owner's chats get his own words
            try:
                words = call_mind.Words().note()
                extra = f"{extra}\n\n{words}" if words else extra
            except Exception:
                pass
        try:
            self._chat.refresh_system_prompt(extra=extra)
        except Exception:
            pass

    def refresh(self) -> None:
        """Talk with what she just learned, in the same conversation. Building the
        prompt takes seconds, so nobody waits for it: the old one serves meanwhile."""
        if self._chat is not None:
            self._load_prompt()

    def warm(self) -> None:
        """Build the prompt ahead of time so the first answer is not slow."""
        with self._lock:
            self._ensure()

    def __call__(self, text: str) -> str:
        with self._lock:
            self._ensure()
            reply = self._loop.run_until_complete(self._chat.chat(text))
        if str(reply or "").strip().startswith(_NO_ANSWER):
            return _local_answer(text)
        return reply


# ── images ───────────────────────────────────────────────────────────────────

_IMAGE_MAX_BYTES = 10 * 1024 * 1024
_MAX_IMAGES = 3  # per message
_SEE_PROMPT = (
    "Alguien le mandó esta imagen a ERIS en Discord. Describí en español lo que se ve, "
    "con detalle, y copiá textualmente todo el texto que aparezca (carteles, memes, "
    "pantallas, chats), en su idioma original. No inventes lo que no se ve.")


def see_image(image: bytes, mime: str, question: str = "") -> str:
    """What the Gemini vision chain sees; RuntimeError when no model can look."""
    from core import telegram_channel
    return telegram_channel.see_image(image, mime, question, intro=_SEE_PROMPT)


def _images(message) -> list:
    """The image attachments worth looking at (at most three, none over 10 MB)."""
    found = []
    for att in getattr(message, "attachments", None) or []:
        mime = str(getattr(att, "content_type", "") or "").split(";")[0].strip().lower()
        if mime.startswith("image/") and 0 < int(getattr(att, "size", 0) or 0) <= _IMAGE_MAX_BYTES:
            found.append((att, mime))
    return found[:_MAX_IMAGES]


# ── permission questions to the owner ────────────────────────────────────────

class Approvals:
    """Yes/No questions waiting for the owner. Only the owner's press counts,
    each question is answered once, and no answer in time means no."""

    def __init__(self, timeout: float = 120):
        self.timeout = timeout
        self._pending: dict[str, dict] = {}
        self._lock = threading.Lock()

    def open(self) -> tuple[str, dict]:
        token = secrets.token_hex(8)
        slot = {"event": threading.Event(), "answer": False}
        with self._lock:
            self._pending[token] = slot
        return token, slot

    def cancel(self, token: str) -> None:
        with self._lock:
            self._pending.pop(token, None)

    def press(self, token: str, user_id, owner_id, yes: bool) -> str:
        if owner_id is None or user_id != owner_id:
            return "ignored"
        with self._lock:
            slot = self._pending.pop(token, None)
        if slot is None:
            return "stale"
        slot["answer"] = bool(yes)
        slot["event"].set()
        return "approved" if yes else "denied"

    def wait(self, token: str, slot: dict) -> tuple[bool, bool]:
        """(answered, allowed) once the owner pressed a button or time ran out."""
        answered = slot["event"].wait(self.timeout)
        self.cancel(token)
        return answered, bool(slot["answer"]) if answered else False


_PRESS_REPLIES = {"approved": "Hecho", "denied": "Cancelado",
                  "stale": "Esa pregunta ya no está esperando.",
                  "ignored": "Solo mi dueño puede responder esto."}


# ── the core (no Discord connection needed) ──────────────────────────────────

class DiscordCore:
    def __init__(self, owner_id: int | None, bot_id: int, brain_factory=None, log=print,
                 see=None, make_view=None, people=None):
        self.owner_id = owner_id
        self.bot_id = bot_id
        self.brain_factory = brain_factory or self._new_brain
        self.see = see or see_image
        self.make_view = make_view or self._buttons
        self.approvals = Approvals()
        if people is None:
            from core.discord_people import People
            people = People()
        self.people = people
        self._introduced: dict = {}  # conversation key -> people she already recalled there
        self._loop = None       # the bot's event loop, seen in the owner's DMs
        self._owner_dm = None   # where permission questions go
        self.log = log
        self.voice = None  # VoiceManager once connected to Discord
        self._brains: dict = {}

    def _new_brain(self, key) -> Brain:
        """Tools only in the owner's private chat; servers and calls just talk."""
        if self.owner_id is not None and tuple(key) == ("dm", self.owner_id):
            return Brain(tools=True, ask=self.ask_owner)
        return Brain()

    def _buttons(self, token: str):
        import discord

        core = self

        class _Ask(discord.ui.View):
            def __init__(self):
                super().__init__(timeout=core.approvals.timeout)

            async def _press(self, interaction, yes: bool):
                outcome = core.approvals.press(token, getattr(interaction.user, "id", None),
                                               core.owner_id, yes)
                await interaction.response.send_message(_PRESS_REPLIES[outcome], ephemeral=True)

            @discord.ui.button(label="Sí, dale", style=discord.ButtonStyle.success)
            async def yes(self, interaction, button):
                await self._press(interaction, True)

            @discord.ui.button(label="No", style=discord.ButtonStyle.danger)
            async def no(self, interaction, button):
                await self._press(interaction, False)
        return _Ask()

    def ask_owner(self, question: str) -> bool:
        """Ask the owner in their private chat with Yes/No buttons and wait
        (called from a worker thread, never from the bot's loop)."""
        loop, channel = self._loop, self._owner_dm
        if loop is None or channel is None or loop.is_closed():
            return False  # nobody to ask: fail closed
        token, slot = self.approvals.open()

        async def post():  # the view is built on the bot's loop
            return await channel.send(f"Necesito tu permiso:\n\n{question}",
                                      view=self.make_view(token))
        try:
            sent = asyncio.run_coroutine_threadsafe(post(), loop).result(timeout=20)
        except Exception as e:
            self.approvals.cancel(token)
            self.log(f"[Discord] could not ask: {redact(e)}")
            return False
        answered, allowed = self.approvals.wait(token, slot)
        verdict = "Permitido." if allowed else ("Denegado." if answered else "Sin respuesta: no lo hice.")
        try:
            asyncio.run_coroutine_threadsafe(
                sent.edit(content=f"{question}\n\n{verdict}", view=None), loop).result(timeout=20)
        except Exception:
            pass
        return allowed

    def allowed_guild(self, guild) -> bool:
        return guild is not None and self.owner_id is not None and \
            getattr(guild, "owner_id", None) == self.owner_id

    def addressed(self, message) -> bool:
        if any(getattr(m, "id", None) == self.bot_id for m in getattr(message, "mentions", []) or []):
            return True
        ref = getattr(message, "reference", None)
        resolved = getattr(ref, "resolved", None) if ref else None
        if getattr(getattr(resolved, "author", None), "id", None) == self.bot_id:
            return True
        return bool(_NAME_RE.search(_plain(getattr(message, "content", ""))))

    def _brain(self, key):
        brain = self._brains.pop(key, None)
        if brain is None:  # a fresh conversation has heard about nobody yet
            brain = self.brain_factory(key)
            self._introduced.pop(key, None)
        self._brains[key] = brain  # most recent last
        while len(self._brains) > _MAX_BRAINS:
            oldest = next(iter(self._brains))
            self._brains.pop(oldest)
            self._introduced.pop(oldest, None)
        return brain

    def forget(self, key) -> None:
        """Drop one conversation (its brain and who was already recalled)."""
        self._brains.pop(key, None)
        self._introduced.pop(key, None)

    def memory_note(self, key, user_id) -> str:
        """What she remembers of this person, only the first time they speak
        in this conversation."""
        known = self._introduced.setdefault(key, set())
        if user_id in known:
            return ""
        known.add(user_id)
        try:
            return self.people.recall(user_id)
        except Exception:
            return ""

    def remember(self, user_id, name: str, said: str, reply: str) -> None:
        try:
            self.people.seen(user_id, name, said, reply)
        except Exception as e:
            self.log(f"[Discord] could not remember {name}: {e}")

    def _turn(self, message) -> str:
        text = str(getattr(message, "content", "") or "")
        text = re.sub(rf"<@!?{self.bot_id}>", "Eris", text).strip()
        return f"{message.author.display_name}: {text}"

    async def on_message(self, message) -> str:
        author = getattr(message, "author", None)
        if author is None or getattr(author, "bot", False) or author.id == self.bot_id:
            return "ignored"
        if self.owner_id is None:
            return "ignored"
        guild = getattr(message, "guild", None)
        if guild is None:
            if author.id != self.owner_id:
                return "ignored"
            self._loop, self._owner_dm = asyncio.get_running_loop(), message.channel
            command = voice_command(message.content) if self.voice is not None else None
            if command == "join":
                ok = await self.voice.join_owner()
                await message.channel.send("¡Voy para allá!" if ok else _NOT_IN_CALL)
                return "joined"
            if command == "leave":
                await self.voice.leave_all()
                await message.channel.send("Listo, me voy de la llamada. ¡Chau!")
                return "left"
            if self.voice is not None:
                reply = await self.voice.music_owner(message.content)
                if reply:
                    await message.channel.send(reply)
                    return "music"
            key = ("dm", author.id)
        else:
            if not self.allowed_guild(guild):
                return "ignored"
            if not self.addressed(message):
                return "quiet"
            command = voice_command(message.content) if self.voice is not None else None
            if command == "join":
                ok = await self.voice.join_member(author)
                await message.channel.send("¡Voy para allá!" if ok else
                                           "Primero metete vos en un canal de voz y ahí te sigo.")
                return "joined"
            if command == "leave":
                await self.voice.leave(guild)
                await message.channel.send("Listo, me voy de la llamada. ¡Chau!")
                return "left"
            if self.voice is not None:
                reply = await self.voice.music(guild, author, message.content)
                if reply:
                    await message.channel.send(reply)
                    return "music"
            key = ("guild", guild.id, message.channel.id)
        brain = self._brain(key)
        turn = self._turn(message)
        said = turn.split(": ", 1)[1]
        async with message.channel.typing():
            looks = await self._look(message)
            if looks is None:
                return "unseen"
            for seen in looks:
                turn += (f"\n[{author.display_name} mandó una imagen. Lo que se ve en ella:\n"
                         f"{seen}]")
            if looks:
                said = f"{said} (mandó {len(looks)} imagen/es)".strip()
            note = self.memory_note(key, author.id)
            state_of = getattr(self.voice, "music_state", None) if guild is not None else None
            state = state_of(guild) if callable(state_of) else ""
            if state:
                turn = f"{state}\n{turn}"
            try:
                reply = await asyncio.get_running_loop().run_in_executor(
                    None, brain, f"{note}\n\n{turn}" if note else turn)
            except Exception as e:
                self.log(f"[Discord] brain failed: {redact(e)}")
                reply = _STUCK
                self._introduced.get(key, set()).discard(author.id)  # recall again next time
            else:
                if not str(reply or "").strip():
                    reply = _STUCK  # no brain answered: never silence in a chat
                commands, reply = split_music_tags(reply)
                for command in commands if self.voice is not None else []:
                    self.log(f"[Discord] música pedida por el cerebro: {command}")
                    done = await (self.voice.music_owner("", command) if guild is None else
                                  self.voice.music(guild, author, "", command))
                    if done:
                        reply = f"{reply}\n{done}" if reply else done
                if reply != _STUCK:
                    self.remember(author.id, author.display_name, said, reply)
        for part in split_text(redact(reply)):
            await message.channel.send(part)
        return "answered"

    async def _look(self, message) -> list | None:
        """What each image in the message shows; None (after telling the
        channel) when no vision model could look at them."""
        found = _images(message)
        if not found:
            return []
        loop = asyncio.get_running_loop()
        question = str(getattr(message, "content", "") or "").strip()
        seen = []
        try:
            for att, mime in found:
                data = await att.read()
                seen.append(await loop.run_in_executor(None, self.see, data, mime, question))
        except Exception as e:
            self.log(f"[Discord] could not see an image: {redact(e)}")
            await message.channel.send(f"No pude ver la imagen: {redact(e)}")
            return None
        return seen


# ── voice calls ──────────────────────────────────────────────────────────────

# Called with True when she enters a Discord call and False when she leaves,
# so the desktop voice can stay quiet meanwhile (main.py registers it).
_CALL_HOOKS: list = []


def on_call_change(callback) -> None:
    _CALL_HOOKS.append(callback)


def _notify_call(active: bool) -> None:
    for cb in list(_CALL_HOOKS):
        try:
            cb(bool(active))
        except Exception as e:
            print(f"[Discord] call hook failed: {e}")


class DesktopMute:
    """Mutes the desktop voice while she is in a call and restores the
    owner's own choice afterwards."""

    def __init__(self, get_muted, set_muted):
        self._get = get_muted
        self._set = set_muted
        self._saved = None

    def __call__(self, active: bool) -> None:
        if active:
            if self._saved is None:
                self._saved = bool(self._get())
                self._set(True)
        elif self._saved is not None:
            self._set(self._saved)
            self._saved = None


MEANT_WAIT = 8.0  # seconds to work out a misheard song title
RESCUE_FROM = int(2.5 * 32000)  # bytes of 16 kHz audio
JOIN_RETRY_WAIT = 4.0  # seconds before the second try to enter a call


class VoiceManager:
    """Carries out the voice decisions of core.discord_voice on a live client."""

    def __init__(self, client, core: DiscordCore, log=print):
        self.client = client
        self.core = core
        self.log = log
        self._speakers: dict = {}
        self._listeners: dict = {}
        self._mixers: dict = {}
        self._players: dict = {}
        self._students: dict = {}
        self.songs = call_mind.Songs()

    def _vc(self, guild):
        return getattr(guild, "voice_client", None)

    async def _play(self, guild, pcm: bytes) -> None:
        """Her voice goes through the call's mixer, over any music."""
        vc = self._vc(guild)
        if vc is None or not vc.is_connected():
            return
        done = asyncio.Event()
        loop = asyncio.get_running_loop()
        self._mixer(guild).say(pcm, lambda: loop.call_soon_threadsafe(done.set))
        self._kick(guild)
        try:  # 48 kHz stereo int16 = 192000 bytes a second
            await asyncio.wait_for(done.wait(), timeout=len(pcm) / 192000 + 10)
        except asyncio.TimeoutError:
            self.log("[Discord] voice clip timed out")

    def _mixer(self, guild) -> Mixer:
        mixer = self._mixers.get(guild.id)
        if mixer is None:
            loop = asyncio.get_running_loop()
            mixer = Mixer(on_music_end=lambda g=guild: loop.call_soon_threadsafe(
                self._music_ended, g))
            self._mixers[guild.id] = mixer
        return mixer

    def _kick(self, guild) -> None:
        """Start the call's audio when the mixer has something and it is idle."""
        vc, mixer = self._vc(guild), self._mixers.get(guild.id)
        if vc is None or mixer is None or not vc.is_connected() or vc.is_playing():
            return
        if not mixer.has_content():
            return
        loop = asyncio.get_running_loop()
        # a player that just ran dry restarts here if something arrived meanwhile
        vc.play(mixer, after=lambda e, g=guild: loop.call_soon_threadsafe(self._kick, g))

    def _speaking(self, guild) -> bool:
        """Her voice is playing, or more of the same answer is still to come."""
        mixer = self._mixers.get(guild.id)
        if mixer is not None and mixer.speaking():
            return True
        sp = self._speakers.get(guild.id)
        return bool(sp is not None and sp.busy())  # read-only, from the ear thread

    def _music_ended(self, guild) -> None:
        player = self._players.get(guild.id)
        if player is not None:
            player.music_ended()

    def _player(self, guild) -> MusicPlayer:
        player = self._players.get(guild.id)
        if player is None:
            player = MusicPlayer(self._mixer(guild), kick=lambda g=guild: self._kick(g),
                                 log=self.log, verdict=self.songs.verdict)
            self._players[guild.id] = player
        return player

    def interrupt(self, guild) -> None:
        """Someone talked over her: stop her voice now; the music goes on."""
        sp = self._speakers.get(guild.id)
        if sp is not None:
            sp.cancel()
        mixer = self._mixers.get(guild.id)
        if mixer is not None:
            mixer.clear_voice()

    def music_state(self, guild) -> str:
        player = self._players.get(getattr(guild, "id", None))
        return player.state() if player is not None else ""

    def _takes(self, guild, command) -> bool:
        """Controls only count while there is music; a song request always does.
        "Otra vez" also works when the song has just ended."""
        if command is None or command[0] in ("hush", "unhush"):
            return False
        player = self._players.get(guild.id)
        return command[0] in (*discord_music.PLAYS, "refine") or (player is not None and (
            player.busy or command[0] in ("stop", "clear")  # said twice: she says there is nothing left
            or (command[0] == "again" and player.has_last())))

    @staticmethod
    def _written(text: str):
        """The order of a typed message: read whole first, then the loose patterns."""
        orders = [o for o in call_orders.understand(text) if o[0] not in ("hush", "unhush")]
        return orders[0] if len(orders) == 1 else music_command(text)

    async def music(self, guild, member, text: str, command=None) -> str | None:
        """A music request written in a server's chat (or one her brain asked
        for); None when it is not one."""
        command = command or self._written(text)
        if not self._takes(guild, command):
            return None
        vc = self._vc(guild)
        if vc is None or not vc.is_connected():
            channel = getattr(getattr(member, "voice", None), "channel", None)
            if channel is None or getattr(getattr(channel, "guild", None), "id", None) != guild.id:
                return "Metete en un canal de voz y ahí te la pongo."
            await self.join(channel)
        return await self._player(guild).handle(command)

    async def music_owner(self, text: str, command=None) -> str | None:
        """A music request from the owner's private chat: the call she is in, or his."""
        command = command or self._written(text)
        if command is None:
            return None
        guilds = [g for g in getattr(self.client, "guilds", []) or [] if self.core.allowed_guild(g)]
        target = next((g for g in guilds if self._vc(g) is not None
                       and self._vc(g).is_connected()), None)
        if target is None:
            target = next((g for g in guilds if getattr(getattr(g.get_member(self.core.owner_id),
                           "voice", None), "channel", None) is not None), None)
        if target is None:
            return _NOT_IN_CALL if command[0] == "play" else None
        return await self.music(target, target.get_member(self.core.owner_id), text, command)

    def _voice_music(self, guild, text: str, loop, command=None) -> bool:
        """Music orders heard in the call, or one her brain asked for (runs on the
        ear's thread). True when it took the phrase."""
        heard = command is None or command[0] == "refine"  # said aloud: written as it sounded
        orders = [command] if command is not None else call_orders.understand(text)
        orders = [o for o in orders if self._takes(guild, o)]
        if not orders:
            return False

        async def meant(song: str) -> str:
            try:
                title = await asyncio.wait_for(
                    asyncio.to_thread(discord_music.song_as_meant, song, songs=self.songs), MEANT_WAIT)
            except Exception:
                return song
            if title != song:
                self.log(f"[Discord] song heard as '{song}', meant '{title}'")
            return title

        async def run():
            for verb, arg in orders:
                asked = ""
                if heard and verb in discord_music.PLAYS:
                    asked, arg = arg, await meant(arg)
                elif verb == "refine":
                    asked, arg = arg[1], (arg[0], await meant(arg[1]))
                reply = await self._player(guild).handle((verb, arg), asked=asked)
                self.log(f"[Discord] música {verb}: {reply or '(nada que decir)'}")
                if reply:
                    self._speaker(guild).say(reply)
        asyncio.run_coroutine_threadsafe(run(), loop)
        return True

    def _speaker(self, guild) -> Speaker:
        sp = self._speakers.get(guild.id)
        if sp is None:
            sp = Speaker(play=lambda pcm, g=guild: self._play(g, pcm), log=self.log)
            sp.start()
            self._speakers[guild.id] = sp
        return sp

    async def join(self, channel) -> None:
        vc = self._vc(channel.guild)
        if vc is not None and vc.is_connected():
            if vc.channel.id != channel.id:
                await vc.move_to(channel)
        else:
            # a new call: what was said in the last one stays in her people memory,
            # not in the conversation she answers from
            self.core.forget(("voice", channel.guild.id))
            try:
                from core import discord_ear
                from discord.ext import voice_recv
                discord_ear.install_dave()
                try:
                    vc = await channel.connect(cls=voice_recv.VoiceRecvClient)
                except OSError as e:  # Windows out of resources for a moment
                    self.log(f"[Discord] call failed ({type(e).__name__} {getattr(e, 'winerror', '')}); trying again")
                    await asyncio.sleep(JOIN_RETRY_WAIT)
                    vc = await channel.connect(cls=voice_recv.VoiceRecvClient)
            except ImportError:
                vc = await channel.connect()  # speaks, but cannot listen
        self._listen(channel.guild)
        from core.discord_voice import arrival
        self._speaker(channel.guild).say(arrival())
        asyncio.get_running_loop().create_task(self._dave_report(channel.guild))

    async def _dave_report(self, guild) -> None:
        """Diagnostic: how the end-to-end encryption of the call is doing."""
        for wait in (2, 3, 5, 10, 20):
            await asyncio.sleep(wait)
            conn = getattr(self._vc(guild), "_connection", None)
            ses = getattr(conn, "dave_session", None)
            try:
                users = ses.get_user_ids() if ses is not None else None
            except Exception as e:
                users = f"? {e}"
            self.log(f"[Discord] DAVE v{getattr(conn, 'dave_protocol_version', '?')} "
                     f"session={'none' if ses is None else getattr(ses, 'status', '?')} "
                     f"ready={getattr(ses, 'ready', None)} users={users}")

    def _listen(self, guild) -> None:
        """Hear everyone in the call and answer what is said to her."""
        vc = self._vc(guild)
        if vc is None or not hasattr(vc, "listen") or vc.is_listening():
            return
        from discord.ext import voice_recv

        from core import discord_ear, owner_mic
        loop = asyncio.get_running_loop()
        speaker = self._speaker(guild)
        brain = self.core._brain(("voice", guild.id))
        if hasattr(brain, "warm"):  # ready before the first question
            loop.run_in_executor(None, brain.warm)

        def people() -> list:
            ch = getattr(self._vc(guild), "channel", None)
            return [m for m in getattr(ch, "members", []) or [] if not m.bot]

        def humans() -> int:
            return len(people())

        def roster(user_id) -> str:
            return call_mind.roster_note([(m.id, m.display_name, m.id == self.core.owner_id)
                                          for m in people()], user_id, self.core.people)

        def others(user_id) -> list:
            return [n for m in people() if m.id != user_id
                    for n in (m.display_name, self.core.people.nickname(m.id)) if n]

        def hear(pcm16: bytes) -> str:
            # a second try with Whisper blocks everyone for seconds: not for a short
            # noise, and never over a song
            player = self._players.get(guild.id)
            calm = player is None or player.now is None
            return discord_ear.whisper_transcribe(pcm16, rescue=calm and len(pcm16) >= RESCUE_FROM)

        journal = call_mind.Journal()
        student = call_mind.Student(journal, call_mind.Words(), people=self.core.people,
                                    learned=getattr(brain, "refresh", None), log=self.log)
        self._students[guild.id] = student

        listener = discord_ear.Listener(
            transcribe=hear, brain=brain,
            say=lambda text: loop.call_soon_threadsafe(speaker.say, text),
            humans=humans, log=self.log, journal=journal, roster=roster, others=others,
            note=lambda uid, key=("voice", guild.id): self.core.memory_note(key, uid),
            remember=self.core.remember,
            command=lambda verb: verb == "leave" and asyncio.run_coroutine_threadsafe(
                self.leave(guild), loop),
            music=lambda text: self._voice_music(guild, text, loop),
            music_do=lambda command: self._voice_music(guild, "", loop, command),
            music_state=lambda: self.music_state(guild),
            speaking=lambda: self._speaking(guild),
            interrupt=lambda: loop.call_soon_threadsafe(self.interrupt, guild))
        listener.start()
        old = self._listeners.pop(guild.id, None)
        if old is not None:
            old.stop()
        self._listeners[guild.id] = listener
        ear = discord_ear.Ear()
        barge = discord_ear.BargeIn()
        manager = self
        heard: set = set()
        log = self.log

        class _EarSink(voice_recv.AudioSink):
            def wants_opus(self) -> bool:
                return False

            def write(self, user, data) -> None:
                if user is None or getattr(user, "bot", False) or not getattr(data, "pcm", None):
                    return
                if user.id not in heard:
                    heard.add(user.id)
                    log(f"[Discord] oigo a {user.display_name} (descifrado: {discord_ear.STATS})")
                partner = listener.in_window(user.id) or humans() <= 1
                if barge.feed(user.id, data.pcm, manager._speaking(guild), partner):
                    log(f"[Discord] {user.display_name} me interrumpió (voz)")
                    listener.barged()
                    loop.call_soon_threadsafe(manager.interrupt, guild)
                for uid, name, utt in ear.feed(user.id, user.display_name, data.pcm):
                    if uid == manager.core.owner_id:
                        try:
                            better = owner_mic.clean(utt)
                        except Exception as e:  # never deaf because of this
                            log(f"[Discord] real microphone not used: {type(e).__name__}: {e}")
                            better = utt
                        if better is not utt:
                            log("[Discord] (lo tomé de su micrófono real)")
                            utt = better
                    listener.submit(uid, name, utt)
                    student.tick()

            def cleanup(self) -> None:
                pass

        vc.listen(voice_recv.SilenceGeneratorSink(_EarSink()))

    async def join_member(self, member) -> bool:
        channel = getattr(getattr(member, "voice", None), "channel", None)
        if channel is None or not self.core.allowed_guild(getattr(channel, "guild", None)):
            return False
        await self.join(channel)
        return True

    async def join_owner(self) -> bool:
        """Follow the owner into the call they are in, in one of their servers."""
        for guild in getattr(self.client, "guilds", []) or []:
            if not self.core.allowed_guild(guild):
                continue
            member = guild.get_member(self.core.owner_id)
            channel = getattr(getattr(member, "voice", None), "channel", None)
            if channel is not None:
                await self.join(channel)
                return True
        return False

    async def leave_all(self) -> None:
        for guild in list(getattr(self.client, "guilds", []) or []):
            if self._vc(guild) is not None:
                await self.leave(guild)

    async def leave(self, guild) -> None:
        player = self._players.pop(guild.id, None)
        if player is not None:
            player.stop()
        mixer = self._mixers.pop(guild.id, None)
        if mixer is not None:
            mixer.close()
        listener = self._listeners.pop(guild.id, None)
        if listener is not None:
            listener.stop()
        student = self._students.pop(guild.id, None)
        if student is not None:
            student.tick(ending=True)
        vc = self._vc(guild)
        if vc is not None and hasattr(vc, "stop_listening"):
            try:
                vc.stop_listening()
            except Exception:
                pass
        sp = self._speakers.pop(guild.id, None)
        if sp is not None:
            await sp.close()
        vc = self._vc(guild)
        if vc is not None:
            await vc.disconnect(force=False)

    async def on_voice_state_update(self, member, before, after) -> None:
        if member.id == self.core.bot_id:
            _notify_call(getattr(after, "channel", None) is not None)
            return
        vc = self._vc(member.guild)
        here = vc.channel if vc is not None and vc.is_connected() else None
        for act in voice_actions(member, before, after, here,
                                 owner_id=self.core.owner_id, bot_id=self.core.bot_id):
            if act[0] == "join":
                await self.join(act[1])
            elif act[0] == "say":
                self._speaker(member.guild).say(act[1])
            elif act[0] == "leave":
                await self.leave(member.guild)


# ── the running bot ──────────────────────────────────────────────────────────

_BOT = {"thread": None, "client": None, "loop": None}


def _make_client(token: str, log=print):
    import discord

    intents = discord.Intents.default()
    intents.message_content = True
    intents.voice_states = True

    class _Client(discord.Client):
        core: DiscordCore | None = None

        async def on_ready(self):
            self.core = DiscordCore(owner_id=owner_id(), bot_id=self.user.id, log=log)
            self.core.voice = VoiceManager(self, self.core, log=log)
            names = ", ".join(g.name for g in self.guilds if self.core.allowed_guild(g)) or "ninguno"
            log(f"[ERIS] Discord activo como {self.user.name} (servidores: {names})")

        async def on_message(self, message):
            if self.core is not None:
                try:
                    await self.core.on_message(message)
                except Exception as e:
                    log(f"[Discord] message failed: {redact(e, token)}")

        async def on_voice_state_update(self, member, before, after):
            if self.core is not None and self.core.voice is not None:
                try:
                    await self.core.voice.on_voice_state_update(member, before, after)
                except Exception as e:
                    log(f"[Discord] voice failed: {redact(e, token)}")

    return _Client(intents=intents)


def start(log=print) -> str:
    """Start the bot on its own thread when it has a token and an owner."""
    t = _BOT.get("thread")
    if t is not None and t.is_alive():
        return "Discord ya está activo."
    token = get_token()
    if not token or owner_id() is None:
        return "Discord no está configurado: corré python scripts/discord_setup.py"

    def run():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        client = _make_client(token, log)
        _BOT.update(client=client, loop=loop)
        try:
            loop.run_until_complete(client.start(token))
        except Exception as e:
            log(f"[Discord] stopped: {redact(e, token)}")
        finally:
            try:
                loop.run_until_complete(client.close())
            except Exception:
                pass
            loop.close()

    th = threading.Thread(target=run, daemon=True, name="eris-discord")
    _BOT["thread"] = th
    th.start()
    return "Discord iniciado."


_CALL_LEAD = r"^\W*(?:(?:eris|eres|oye|ey|hey|dale|bueno|ahora|por favor|porfa)\W+)*"
_CALL_PLACE = (r"\W+(?:(?:a|al|en|de|del|el|la|mi)\W+)*(?:discord|llamada|call|canal de voz)"
               r"(?:\W+(?:de|del|en)\W+(?:el\W+)?discord)?(?:\W+(?:conmigo|ya|ahora|por favor|porfa))*\W*$")
_CALL_JOIN = re.compile(_CALL_LEAD + r"(?:veni|ven|vente|entra|entre|entrar|unite|unete|metete|conectate|"
                        r"sumate|subite|subete)" + _CALL_PLACE)
_CALL_LEAVE = re.compile(_CALL_LEAD + r"(?:sal|sali|salite|salte|salga|salir|andate|vete|desconectate)"
                         + _CALL_PLACE)


def call_request(text: str) -> str | None:
    """'join' or 'leave' when the whole phrase asks only that; anything longer goes
    to the brain ("entrá al Discord y mandale..." has a second part)."""
    plain = _plain(text)
    return "join" if _CALL_JOIN.match(plain) else "leave" if _CALL_LEAVE.match(plain) else None


def desktop_call(text: str) -> str | None:
    """"Eris, entrá al Discord" said on the PC: she joins the owner's call (she used
    to open the Discord app). None when it is something else or the bot is not up."""
    verb = call_request(text)
    client, loop = _BOT.get("client"), _BOT.get("loop")
    voice = getattr(getattr(client, "core", None), "voice", None)
    if verb is None or voice is None or loop is None or loop.is_closed():
        return None
    try:
        done = asyncio.run_coroutine_threadsafe(
            voice.join_owner() if verb == "join" else voice.leave_all(), loop).result(timeout=25)
    except Exception as e:
        print(f"[Discord] call request failed: {type(e).__name__}")
        return "No pude con la llamada de Discord. Probá de nuevo en un ratito."
    if verb == "leave":
        return "Listo, me salí de la llamada."
    return "¡Voy para allá!" if done else _NOT_IN_CALL


def stop() -> str:
    client, loop = _BOT.get("client"), _BOT.get("loop")
    if client is None or loop is None or loop.is_closed():
        return "Discord no estaba activo."
    asyncio.run_coroutine_threadsafe(client.close(), loop)
    return "Discord detenido."


def running() -> bool:
    t = _BOT.get("thread")
    return bool(t is not None and t.is_alive())
