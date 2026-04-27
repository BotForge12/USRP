"""
╔══════════════════════════════════════════════════════════════╗
║          🛡️  ADVANCED DISCORD BOT  — All-in-One             ║
║  Anti-Spam • Ping-Schutz • Tickets • Welcome • Logging       ║
╚══════════════════════════════════════════════════════════════╝

Installation:
    pip install discord.py

Starte mit:
    python bot.py
"""

import discord
from discord.ext import commands, tasks
from discord import app_commands
import asyncio
import json
import os
import re
import time
import random
import datetime
from collections import defaultdict, deque
from typing import Optional

# ══════════════════════════════════════════════════════════════
#  ⚙️  KONFIGURATION — Alle Einstellungen zentral hier anpassen
# ══════════════════════════════════════════════════════════════

CONFIG = {
    # ── Bot-Token ──────────────────────────────────────────────
    "TOKEN": "DEIN_BOT_TOKEN_HIER",          # <- Bot-Token eintragen

    # ── Rollen-IDs ────────────────────────────────────────────
    "ROLES": {
        "admin":          123456789012345678,  # Admin-Rolle ID
        "support":        123456789012345679,  # Support-Rolle ID
        "muted":          123456789012345680,  # Muted-Rolle ID
        "ping_protected": 123456789012345681,  # Rolle, die nicht gepingt werden darf
        "auto_role":      123456789012345682,  # Wird bei Join vergeben (0 = deaktiviert)
    },

    # ── Channel-IDs ───────────────────────────────────────────
    "CHANNELS": {
        "log":            123456789012345683,  # Log-Channel ID
        "welcome":        123456789012345684,  # Willkommens-Channel ID
        "ticket_category":123456789012345685,  # Kategorie für Tickets (Kategorie-ID!)
        "transcript":     123456789012345686,  # Transcript-Channel ID (0 = deaktiviert)
    },

    # ── Anti-Spam ─────────────────────────────────────────────
    "ANTISPAM": {
        "max_messages":   5,      # Max. Nachrichten...
        "time_window":    5,      # ...in X Sekunden
        "delete_window":  60,     # Nachrichten der letzten X Sekunden löschen
        "warn_threshold": 2,      # Warnungen bis Timeout
        "timeout_duration": 300,  # Timeout-Dauer in Sekunden
    },

    # ── Ping-Schutz ───────────────────────────────────────────
    "PING_PROTECTION": {
        "block_everyone": True,   # @everyone/@here blockieren?
        "block_here":     True,
    },

    # ── Ticket-System ─────────────────────────────────────────
    "TICKETS": {
        "categories": [           # Ticket-Kategorien
            {"label": "🛠️ Support",     "value": "support",    "description": "Allgemeiner Support"},
            {"label": "🐛 Bug Report",  "value": "bug",        "description": "Einen Bug melden"},
            {"label": "💡 Vorschlag",   "value": "suggestion", "description": "Idee einreichen"},
            {"label": "💰 Billing",     "value": "billing",    "description": "Zahlungsfragen"},
        ],
        "save_transcripts": True,
    },

    # ── Welcome ───────────────────────────────────────────────
    "WELCOME": {
        "use_embed":   True,
        "color":       0x5865F2,  # Embed-Farbe (Discord-Blau)
        "title":       "Willkommen auf dem Server! 🎉",
        "description": "Hey {user}, schön dass du da bist!\nDu bist unser **{count}.** Mitglied.",
        "footer":      "Viel Spaß auf dem Server!",
    },

    # ── Cooldowns (Sekunden) ───────────────────────────────────
    "COOLDOWNS": {
        "ticket_create": 30,
        "embed_create":  10,
        "giveaway":      60,
    },

    # ── Level-System ──────────────────────────────────────────
    "LEVEL": {
        "xp_per_message":   (10, 25),   # Zufälliger XP-Bereich pro Nachricht
        "xp_cooldown":      60,         # Sekunden zwischen XP-Vergabe
        "level_up_channel": 0,          # Channel für Level-Up (0 = gleicher Channel)
    },
}

# ══════════════════════════════════════════════════════════════
#  📁  DATENPERSISTENZ
# ══════════════════════════════════════════════════════════════

DATA_FILE = "bot_data.json"

def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"tickets": {}, "warnings": {}, "levels": {}, "reaction_roles": {}, "giveaways": {}, "reminders": []}

def save_data(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

DATA = load_data()

# ══════════════════════════════════════════════════════════════
#  🤖  BOT-SETUP
# ══════════════════════════════════════════════════════════════

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# In-Memory Stores
spam_tracker:    dict[int, deque]    = defaultdict(deque)   # user_id -> timestamps
warn_count:      dict[int, int]      = defaultdict(int)
cooldowns:       dict[str, dict]     = defaultdict(dict)
xp_cooldown:     dict[int, float]    = {}

# ══════════════════════════════════════════════════════════════
#  🛠️  HILFSFUNKTIONEN
# ══════════════════════════════════════════════════════════════

def has_role(member: discord.Member, role_key: str) -> bool:
    """Prüft ob ein Member eine bestimmte Rolle hat."""
    role_id = CONFIG["ROLES"].get(role_key, 0)
    return any(r.id == role_id for r in member.roles)

def is_privileged(member: discord.Member) -> bool:
    """Admin oder Support → ignoriert Checks."""
    return has_role(member, "admin") or has_role(member, "support") or member.guild_permissions.administrator

def on_cooldown(user_id: int, action: str) -> float:
    """Gibt verbleibende Cooldown-Zeit zurück (0 = kein Cooldown)."""
    cd = CONFIG["COOLDOWNS"].get(action, 0)
    last = cooldowns[action].get(user_id, 0)
    remaining = cd - (time.time() - last)
    return max(0.0, remaining)

def set_cooldown(user_id: int, action: str):
    cooldowns[action][user_id] = time.time()

async def send_log(guild: discord.Guild, embed: discord.Embed):
    """Sendet einen Log-Eintrag in den Log-Channel."""
    ch = guild.get_channel(CONFIG["CHANNELS"]["log"])
    if ch:
        try:
            await ch.send(embed=embed)
        except discord.Forbidden:
            pass

def log_embed(title: str, description: str, color: int = 0xFF6B6B, user: discord.Member = None) -> discord.Embed:
    e = discord.Embed(title=f"📋 {title}", description=description, color=color, timestamp=datetime.datetime.utcnow())
    if user:
        e.set_thumbnail(url=user.display_avatar.url)
        e.set_footer(text=f"User-ID: {user.id}")
    return e

# ══════════════════════════════════════════════════════════════
#  🛡️  ANTI-SPAM SYSTEM
# ══════════════════════════════════════════════════════════════

@bot.listen("on_message")
async def anti_spam_check(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    if is_privileged(message.author):
        return

    cfg = CONFIG["ANTISPAM"]
    uid = message.author.id
    now = time.time()

    # Nachrichten-Queue pflegen
    q = spam_tracker[uid]
    q.append(now)
    while q and now - q[0] > cfg["time_window"]:
        q.popleft()

    if len(q) >= cfg["max_messages"]:
        # Spam erkannt!
        q.clear()
        warn_count[uid] += 1
        wc = warn_count[uid]

        # Alle Nachrichten der letzten 60s löschen
        deleted = 0
        cutoff = now - cfg["delete_window"]
        for ch in message.guild.text_channels:
            try:
                msgs = [
                    m async for m in ch.history(limit=100)
                    if m.author.id == uid and m.created_at.timestamp() > cutoff
                ]
                if msgs:
                    await ch.delete_messages(msgs)
                    deleted += len(msgs)
            except (discord.Forbidden, discord.HTTPException):
                pass

        # Verwarnung
        try:
            await message.channel.send(
                f"⚠️ {message.author.mention} — **Spam erkannt!** "
                f"({deleted} Nachrichten gelöscht | Warnung **{wc}/{cfg['warn_threshold']}**)",
                delete_after=8
            )
        except discord.Forbidden:
            pass

        # Timeout bei wiederholtem Spam
        if wc >= cfg["warn_threshold"]:
            warn_count[uid] = 0
            try:
                until = discord.utils.utcnow() + datetime.timedelta(seconds=cfg["timeout_duration"])
                await message.author.timeout(until, reason="Wiederholter Spam")
                await message.channel.send(
                    f"🔇 {message.author.mention} wurde für **{cfg['timeout_duration']//60} Minuten** getimeouted.",
                    delete_after=10
                )
            except discord.Forbidden:
                pass

        # Log
        await send_log(message.guild, log_embed(
            "Spam-Vorfall",
            f"**User:** {message.author.mention}\n"
            f"**Channel:** {message.channel.mention}\n"
            f"**Gelöscht:** {deleted} Nachrichten\n"
            f"**Warnung Nr.:** {wc}",
            0xFF6B6B, message.author
        ))

# ══════════════════════════════════════════════════════════════
#  🚫  PING-SCHUTZ
# ══════════════════════════════════════════════════════════════

@bot.listen("on_message")
async def ping_protection(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    if is_privileged(message.author):
        return

    cfg_ping = CONFIG["PING_PROTECTION"]
    protected_id = CONFIG["ROLES"]["ping_protected"]
    violations = []

    # @everyone / @here
    if cfg_ping["block_everyone"] and message.mention_everyone:
        violations.append("@everyone/@here")

    # Geschützte Rolle gepingt?
    for role in message.role_mentions:
        if role.id == protected_id:
            violations.append(f"geschützte Rolle {role.name}")

    # Einzelne User mit geschützter Rolle gepingt?
    for user in message.mentions:
        member = message.guild.get_member(user.id)
        if member and any(r.id == protected_id for r in member.roles):
            violations.append(f"geschützten User {member.display_name}")

    if violations:
        try:
            await message.delete()
        except discord.Forbidden:
            pass

        desc = ", ".join(violations)
        try:
            await message.channel.send(
                f"🚫 {message.author.mention} — Du darfst **{desc}** nicht pingen!",
                delete_after=6
            )
        except discord.Forbidden:
            pass

        await send_log(message.guild, log_embed(
            "Ping-Verstoß",
            f"**User:** {message.author.mention}\n"
            f"**Channel:** {message.channel.mention}\n"
            f"**Verstoß:** {desc}",
            0xFFA500, message.author
        ))

# ══════════════════════════════════════════════════════════════
#  🎫  TICKET-SYSTEM
# ══════════════════════════════════════════════════════════════

class TicketCategorySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=c["label"], value=c["value"], description=c["description"])
            for c in CONFIG["TICKETS"]["categories"]
        ]
        super().__init__(placeholder="📂 Wähle eine Kategorie...", options=options)

    async def callback(self, interaction: discord.Interaction):
        remaining = on_cooldown(interaction.user.id, "ticket_create")
        if remaining > 0:
            await interaction.response.send_message(f"⏳ Warte noch **{remaining:.0f}s** bevor du ein neues Ticket erstellen kannst.", ephemeral=True)
            return

        category_id = CONFIG["CHANNELS"]["ticket_category"]
        category = interaction.guild.get_channel(category_id)
        cat_label = self.values[0]

        # Prüfen ob User schon ein offenes Ticket hat
        for ch in interaction.guild.text_channels:
            if ch.name.startswith(f"ticket-{interaction.user.name.lower()}"):
                await interaction.response.send_message("❌ Du hast bereits ein offenes Ticket!", ephemeral=True)
                return

        # Berechtigungen setzen
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        }
        support_role = interaction.guild.get_role(CONFIG["ROLES"]["support"])
        if support_role:
            overwrites[support_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        admin_role = interaction.guild.get_role(CONFIG["ROLES"]["admin"])
        if admin_role:
            overwrites[admin_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        ch_name = f"ticket-{interaction.user.name.lower()}-{cat_label}"[:100]
        ticket_ch = await interaction.guild.create_text_channel(
            ch_name,
            category=category,
            overwrites=overwrites,
            topic=f"Ticket von {interaction.user} | Kategorie: {cat_label}"
        )

        # Ticket in Daten speichern
        DATA["tickets"][str(ticket_ch.id)] = {
            "user_id": interaction.user.id,
            "category": cat_label,
            "created_at": datetime.datetime.utcnow().isoformat(),
            "status": "open"
        }
        save_data(DATA)
        set_cooldown(interaction.user.id, "ticket_create")

        # Ticket-Embed senden
        e = discord.Embed(
            title=f"🎫 Ticket — {cat_label}",
            description=f"Hallo {interaction.user.mention}!\n\nBeschreibe dein Anliegen so genau wie möglich.\nDas Support-Team wird sich bald bei dir melden.",
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow()
        )
        e.set_footer(text=f"Ticket-ID: {ticket_ch.id}")

        view = TicketCloseView()
        await ticket_ch.send(embed=e, view=view)
        await interaction.response.send_message(f"✅ Ticket erstellt: {ticket_ch.mention}", ephemeral=True)

        await send_log(interaction.guild, log_embed(
            "Ticket erstellt",
            f"**User:** {interaction.user.mention}\n**Channel:** {ticket_ch.mention}\n**Kategorie:** {cat_label}",
            0x57F287
        ))


class TicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🔒 Ticket schließen", style=discord.ButtonStyle.danger, custom_id="close_ticket")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        ch = interaction.channel
        ticket = DATA["tickets"].get(str(ch.id))
        if not ticket:
            await interaction.response.send_message("❌ Dies ist kein Ticket-Channel.", ephemeral=True)
            return
        if not is_privileged(interaction.user) and interaction.user.id != ticket["user_id"]:
            await interaction.response.send_message("❌ Nur der Ticket-Ersteller oder Support kann das Ticket schließen.", ephemeral=True)
            return

        await interaction.response.send_message("📝 Ticket wird geschlossen und Transcript gespeichert...")

        # Transcript
        if CONFIG["TICKETS"]["save_transcripts"]:
            transcript_ch = interaction.guild.get_channel(CONFIG["CHANNELS"]["transcript"])
            if transcript_ch:
                messages = [m async for m in ch.history(limit=500, oldest_first=True)]
                lines = [f"[{m.created_at.strftime('%Y-%m-%d %H:%M')}] {m.author.display_name}: {m.clean_content}" for m in messages if not m.author.bot]
                content = "\n".join(lines)
                filename = f"transcript_{ch.name}_{datetime.date.today()}.txt"
                file = discord.File(fp=__import__("io").StringIO(content), filename=filename)
                user = interaction.guild.get_member(ticket["user_id"])
                e_tr = discord.Embed(title="📜 Ticket Transcript", color=0x5865F2,
                                     description=f"**Channel:** {ch.name}\n**User:** {user.mention if user else ticket['user_id']}\n**Kategorie:** {ticket.get('category','?')}")
                await transcript_ch.send(embed=e_tr, file=file)

        DATA["tickets"][str(ch.id)]["status"] = "closed"
        save_data(DATA)

        await send_log(interaction.guild, log_embed(
            "Ticket geschlossen",
            f"**Channel:** {ch.name}\n**Geschlossen von:** {interaction.user.mention}",
            0xFF6B6B
        ))

        await asyncio.sleep(3)
        await ch.delete(reason="Ticket geschlossen")

    @discord.ui.button(label="✏️ Umbenennen", style=discord.ButtonStyle.secondary, custom_id="rename_ticket")
    async def rename_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_privileged(interaction.user):
            await interaction.response.send_message("❌ Nur Support/Admin kann Tickets umbenennen.", ephemeral=True)
            return
        await interaction.response.send_modal(RenameTicketModal())


class RenameTicketModal(discord.ui.Modal, title="Ticket umbenennen"):
    new_name = discord.ui.TextInput(label="Neuer Name", placeholder="ticket-neuer-name", max_length=50)

    async def on_submit(self, interaction: discord.Interaction):
        name = re.sub(r"[^a-z0-9\-]", "", self.new_name.value.lower().replace(" ", "-"))
        await interaction.channel.edit(name=f"ticket-{name}")
        await interaction.response.send_message(f"✅ Ticket umbenannt zu `ticket-{name}`", ephemeral=True)


class TicketCreateView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketCategorySelect())


# ══════════════════════════════════════════════════════════════
#  📦  EMBED-SYSTEM
# ══════════════════════════════════════════════════════════════

class EmbedBuilderModal(discord.ui.Modal, title="Embed erstellen"):
    embed_title      = discord.ui.TextInput(label="Titel", required=False, max_length=256)
    embed_description= discord.ui.TextInput(label="Beschreibung", style=discord.TextStyle.paragraph, max_length=4096)
    embed_color      = discord.ui.TextInput(label="Farbe (Hex, z.B. #5865F2)", required=False, default="#5865F2", max_length=7)
    embed_url        = discord.ui.TextInput(label="Bild-URL", required=False, max_length=500)
    embed_footer     = discord.ui.TextInput(label="Footer-Text", required=False, max_length=2048)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            color = int(self.embed_color.value.replace("#", ""), 16)
        except ValueError:
            color = 0x5865F2

        e = discord.Embed(
            title=self.embed_title.value or None,
            description=self.embed_description.value,
            color=color,
            timestamp=datetime.datetime.utcnow()
        )
        if self.embed_url.value:
            e.set_image(url=self.embed_url.value)
        if self.embed_footer.value:
            e.set_footer(text=self.embed_footer.value)

        # Channel-Auswahl
        view = EmbedChannelView(e)
        await interaction.response.send_message("📢 In welchen Channel soll der Embed gesendet werden?", view=view, ephemeral=True)


class EmbedChannelView(discord.ui.View):
    def __init__(self, embed: discord.Embed):
        super().__init__(timeout=60)
        self.embed = embed

    @discord.ui.select(cls=discord.ui.ChannelSelect, placeholder="Channel auswählen...", channel_types=[discord.ChannelType.text])
    async def channel_select(self, interaction: discord.Interaction, select: discord.ui.ChannelSelect):
        channel = select.values[0]
        ch = interaction.guild.get_channel(channel.id)
        if ch:
            await ch.send(embed=self.embed)
            await interaction.response.send_message(f"✅ Embed in {ch.mention} gesendet!", ephemeral=True)
        self.stop()


# ══════════════════════════════════════════════════════════════
#  👋  WELCOME-SYSTEM
# ══════════════════════════════════════════════════════════════

@bot.event
async def on_member_join(member: discord.Member):
    # Auto-Rolle
    auto_role_id = CONFIG["ROLES"].get("auto_role", 0)
    if auto_role_id:
        role = member.guild.get_role(auto_role_id)
        if role:
            try:
                await member.add_roles(role, reason="Auto-Rolle bei Join")
            except discord.Forbidden:
                pass

    # Willkommens-Channel
    ch = member.guild.get_channel(CONFIG["CHANNELS"]["welcome"])
    if not ch:
        return

    cfg = CONFIG["WELCOME"]
    desc = cfg["description"].format(user=member.mention, count=member.guild.member_count)

    if cfg["use_embed"]:
        e = discord.Embed(
            title=cfg["title"],
            description=desc,
            color=cfg["color"],
            timestamp=datetime.datetime.utcnow()
        )
        e.set_thumbnail(url=member.display_avatar.url)
        e.set_footer(text=cfg["footer"])
        e.set_image(url=member.display_avatar.url)
        await ch.send(embed=e)
    else:
        await ch.send(f"👋 {desc}")

    await send_log(member.guild, log_embed(
        "Member beigetreten",
        f"**User:** {member.mention}\n**Account erstellt:** {discord.utils.format_dt(member.created_at, 'R')}",
        0x57F287, member
    ))

@bot.event
async def on_member_remove(member: discord.Member):
    await send_log(member.guild, log_embed(
        "Member verlassen",
        f"**User:** {member.name}#{member.discriminator}\n**War auf dem Server:** {discord.utils.format_dt(member.joined_at, 'R') if member.joined_at else 'Unbekannt'}",
        0xFF6B6B, member
    ))

# ══════════════════════════════════════════════════════════════
#  📜  LOGGING — Gelöschte Nachrichten
# ══════════════════════════════════════════════════════════════

@bot.event
async def on_message_delete(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    if message.content or message.attachments:
        await send_log(message.guild, log_embed(
            "Nachricht gelöscht",
            f"**Autor:** {message.author.mention}\n**Channel:** {message.channel.mention}\n**Inhalt:**\n```{message.content[:1000] or '[kein Text]'}```",
            0xFFA500, message.author
        ))

# ══════════════════════════════════════════════════════════════
#  📊  LEVEL-SYSTEM
# ══════════════════════════════════════════════════════════════

def calculate_level(xp: int) -> int:
    """Berechnet den Level aus XP (quadratisch skaliert)."""
    return int((xp / 100) ** 0.5)

def xp_for_level(lvl: int) -> int:
    return (lvl ** 2) * 100

@bot.listen("on_message")
async def level_system(message: discord.Message):
    if not message.guild or message.author.bot:
        return

    uid = str(message.author.id)
    now = time.time()
    cd = CONFIG["LEVEL"]["xp_cooldown"]

    if now - xp_cooldown.get(message.author.id, 0) < cd:
        return
    xp_cooldown[message.author.id] = now

    if uid not in DATA["levels"]:
        DATA["levels"][uid] = {"xp": 0, "level": 0, "messages": 0}

    gain = random.randint(*CONFIG["LEVEL"]["xp_per_message"])
    DATA["levels"][uid]["xp"] += gain
    DATA["levels"][uid]["messages"] += 1

    old_level = DATA["levels"][uid]["level"]
    new_level = calculate_level(DATA["levels"][uid]["xp"])

    if new_level > old_level:
        DATA["levels"][uid]["level"] = new_level
        lvl_ch_id = CONFIG["LEVEL"]["level_up_channel"]
        ch = message.guild.get_channel(lvl_ch_id) if lvl_ch_id else message.channel
        if ch:
            e = discord.Embed(
                title="⬆️ Level Up!",
                description=f"{message.author.mention} hat **Level {new_level}** erreicht! 🎉",
                color=0xFFD700
            )
            await ch.send(embed=e)

    save_data(DATA)

# ══════════════════════════════════════════════════════════════
#  🎁  REAKTIONSROLLEN
# ══════════════════════════════════════════════════════════════

@bot.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    if payload.user_id == bot.user.id:
        return
    msg_id = str(payload.message_id)
    if msg_id in DATA["reaction_roles"]:
        emoji_str = str(payload.emoji)
        role_id = DATA["reaction_roles"][msg_id].get(emoji_str)
        if role_id:
            guild = bot.get_guild(payload.guild_id)
            member = guild.get_member(payload.user_id)
            role = guild.get_role(role_id)
            if member and role:
                await member.add_roles(role, reason="Reaktionsrolle")

@bot.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent):
    msg_id = str(payload.message_id)
    if msg_id in DATA["reaction_roles"]:
        emoji_str = str(payload.emoji)
        role_id = DATA["reaction_roles"][msg_id].get(emoji_str)
        if role_id:
            guild = bot.get_guild(payload.guild_id)
            member = guild.get_member(payload.user_id)
            role = guild.get_role(role_id)
            if member and role:
                await member.remove_roles(role, reason="Reaktionsrolle entfernt")

# ══════════════════════════════════════════════════════════════
#  🎉  GIVEAWAY-SYSTEM
# ══════════════════════════════════════════════════════════════

@tasks.loop(seconds=30)
async def giveaway_check():
    now = datetime.datetime.utcnow().timestamp()
    to_end = [gid for gid, g in DATA["giveaways"].items() if not g.get("ended") and g["ends_at"] <= now]
    for gid in to_end:
        g = DATA["giveaways"][gid]
        guild = bot.get_guild(g["guild_id"])
        if not guild:
            continue
        ch = guild.get_channel(g["channel_id"])
        if not ch:
            continue
        try:
            msg = await ch.fetch_message(int(gid))
        except discord.NotFound:
            continue

        # Reaktionen sammeln
        reaction = discord.utils.get(msg.reactions, emoji="🎉")
        users = [u async for u in reaction.users() if not u.bot] if reaction else []

        if users:
            winners = random.sample(users, min(g["winners"], len(users)))
            winner_mentions = ", ".join(w.mention for w in winners)
            await ch.send(f"🎉 **Glückwunsch** {winner_mentions}! Ihr habt **{g['prize']}** gewonnen!")
        else:
            await ch.send(f"😔 Niemand hat am Giveaway für **{g['prize']}** teilgenommen.")

        # Embed aktualisieren
        e = msg.embeds[0] if msg.embeds else discord.Embed()
        e.title = "🎉 Giveaway beendet!"
        e.color = 0xFF6B6B
        await msg.edit(embed=e)
        DATA["giveaways"][gid]["ended"] = True
        save_data(DATA)

# ══════════════════════════════════════════════════════════════
#  ⏰  REMINDER-SYSTEM
# ══════════════════════════════════════════════════════════════

@tasks.loop(seconds=15)
async def reminder_check():
    now = datetime.datetime.utcnow().timestamp()
    done = []
    for r in DATA["reminders"]:
        if r["at"] <= now:
            try:
                ch = bot.get_channel(r["channel_id"])
                user = bot.get_user(r["user_id"])
                if ch and user:
                    await ch.send(f"⏰ {user.mention} — Erinnerung: **{r['text']}**")
            except Exception:
                pass
            done.append(r)
    for r in done:
        DATA["reminders"].remove(r)
    if done:
        save_data(DATA)

# ══════════════════════════════════════════════════════════════
#  📊  STATUS-ANZEIGE
# ══════════════════════════════════════════════════════════════

@tasks.loop(minutes=1)
async def update_status():
    open_tickets = sum(1 for t in DATA["tickets"].values() if t.get("status") == "open")
    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name=f"{open_tickets} offene Tickets | !help"
        )
    )

# ══════════════════════════════════════════════════════════════
#  🎮  SLASH-COMMANDS
# ══════════════════════════════════════════════════════════════

@bot.tree.command(name="ticket", description="Erstelle ein neues Support-Ticket")
async def cmd_ticket(interaction: discord.Interaction):
    view = TicketCreateView()
    e = discord.Embed(
        title="🎫 Ticket erstellen",
        description="Wähle unten eine Kategorie aus, um ein Ticket zu öffnen.",
        color=0x5865F2
    )
    await interaction.response.send_message(embed=e, view=view, ephemeral=True)


@bot.tree.command(name="embed", description="Erstelle einen Embed in einem Channel")
async def cmd_embed(interaction: discord.Interaction):
    if not is_privileged(interaction.user):
        await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
        return
    remaining = on_cooldown(interaction.user.id, "embed_create")
    if remaining > 0:
        await interaction.response.send_message(f"⏳ Warte noch **{remaining:.0f}s**.", ephemeral=True)
        return
    set_cooldown(interaction.user.id, "embed_create")
    await interaction.response.send_modal(EmbedBuilderModal())


@bot.tree.command(name="rank", description="Zeige deinen aktuellen Level/Rang")
async def cmd_rank(interaction: discord.Interaction, user: discord.Member = None):
    target = user or interaction.user
    uid = str(target.id)
    data = DATA["levels"].get(uid, {"xp": 0, "level": 0, "messages": 0})
    lvl = data["level"]
    xp = data["xp"]
    next_lvl_xp = xp_for_level(lvl + 1)

    e = discord.Embed(title=f"📊 Rang von {target.display_name}", color=0x5865F2)
    e.add_field(name="Level", value=f"**{lvl}**", inline=True)
    e.add_field(name="XP", value=f"**{xp}** / {next_lvl_xp}", inline=True)
    e.add_field(name="Nachrichten", value=f"**{data['messages']}**", inline=True)
    progress = int((xp - xp_for_level(lvl)) / (next_lvl_xp - xp_for_level(lvl)) * 20)
    bar = "█" * progress + "░" * (20 - progress)
    e.add_field(name="Fortschritt", value=f"`{bar}` {progress*5}%", inline=False)
    e.set_thumbnail(url=target.display_avatar.url)
    await interaction.response.send_message(embed=e)


@bot.tree.command(name="leaderboard", description="Top 10 Mitglieder nach XP")
async def cmd_leaderboard(interaction: discord.Interaction):
    sorted_users = sorted(DATA["levels"].items(), key=lambda x: x[1]["xp"], reverse=True)[:10]
    e = discord.Embed(title="🏆 Leaderboard", color=0xFFD700)
    for i, (uid, d) in enumerate(sorted_users, 1):
        member = interaction.guild.get_member(int(uid))
        name = member.display_name if member else f"User#{uid}"
        medal = ["🥇","🥈","🥉"][i-1] if i <= 3 else f"**#{i}**"
        e.add_field(name=f"{medal} {name}", value=f"Level {d['level']} • {d['xp']} XP", inline=False)
    await interaction.response.send_message(embed=e)


@bot.tree.command(name="giveaway", description="Starte ein Giveaway")
@app_commands.describe(dauer="Dauer z.B. 10m, 1h, 2d", gewinner="Anzahl Gewinner", preis="Was wird verlost?")
async def cmd_giveaway(interaction: discord.Interaction, dauer: str, gewinner: int, preis: str):
    if not is_privileged(interaction.user):
        await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
        return

    # Dauer parsen
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    match = re.match(r"(\d+)([smhd])", dauer.lower())
    if not match:
        await interaction.response.send_message("❌ Ungültiges Zeitformat! Nutze z.B. `10m`, `1h`, `2d`.", ephemeral=True)
        return
    seconds = int(match.group(1)) * units[match.group(2)]
    ends_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=seconds)

    e = discord.Embed(
        title="🎉 GIVEAWAY",
        description=f"**Preis:** {preis}\n**Gewinner:** {gewinner}\n**Endet:** {discord.utils.format_dt(ends_at, 'R')}\n\nReagiere mit 🎉 um teilzunehmen!",
        color=0xFFD700,
        timestamp=ends_at
    )
    e.set_footer(text=f"Endet am")
    msg = await interaction.channel.send(embed=e)
    await msg.add_reaction("🎉")

    DATA["giveaways"][str(msg.id)] = {
        "guild_id": interaction.guild_id,
        "channel_id": interaction.channel_id,
        "ends_at": ends_at.timestamp(),
        "winners": gewinner,
        "prize": preis,
        "ended": False
    }
    save_data(DATA)
    await interaction.response.send_message(f"✅ Giveaway gestartet in {interaction.channel.mention}!", ephemeral=True)


@bot.tree.command(name="remind", description="Setzt eine Erinnerung")
@app_commands.describe(zeit="z.B. 30m, 2h, 1d", text="Woran soll ich erinnern?")
async def cmd_remind(interaction: discord.Interaction, zeit: str, text: str):
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    match = re.match(r"(\d+)([smhd])", zeit.lower())
    if not match:
        await interaction.response.send_message("❌ Ungültiges Format! z.B. `30m`, `2h`", ephemeral=True)
        return
    seconds = int(match.group(1)) * units[match.group(2)]
    at = (datetime.datetime.utcnow() + datetime.timedelta(seconds=seconds)).timestamp()
    DATA["reminders"].append({"user_id": interaction.user.id, "channel_id": interaction.channel_id, "at": at, "text": text})
    save_data(DATA)
    await interaction.response.send_message(f"⏰ Erinnerung gesetzt für **{zeit}**: {text}", ephemeral=True)


@bot.tree.command(name="reactionrole", description="Erstellt eine Reaktionsrollen-Nachricht")
@app_commands.describe(nachricht="Text der Nachricht", emoji="Emoji", rolle="Rolle die vergeben wird")
async def cmd_reactionrole(interaction: discord.Interaction, nachricht: str, emoji: str, rolle: discord.Role):
    if not is_privileged(interaction.user):
        await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
        return
    e = discord.Embed(title="🎭 Reaktionsrollen", description=f"{nachricht}\n\nReagiere mit {emoji} für die Rolle {rolle.mention}", color=0x5865F2)
    msg = await interaction.channel.send(embed=e)
    await msg.add_reaction(emoji)
    DATA["reaction_roles"][str(msg.id)] = {emoji: rolle.id}
    save_data(DATA)
    await interaction.response.send_message("✅ Reaktionsrollen-Nachricht erstellt!", ephemeral=True)


@bot.tree.command(name="status", description="Zeigt Server-Status und offene Tickets")
async def cmd_status(interaction: discord.Interaction):
    open_t = sum(1 for t in DATA["tickets"].values() if t.get("status") == "open")
    total_t = len(DATA["tickets"])
    e = discord.Embed(title="📊 Server Status", color=0x5865F2, timestamp=datetime.datetime.utcnow())
    e.add_field(name="👥 Mitglieder", value=str(interaction.guild.member_count), inline=True)
    e.add_field(name="🎫 Offene Tickets", value=str(open_t), inline=True)
    e.add_field(name="📁 Tickets gesamt", value=str(total_t), inline=True)
    e.add_field(name="🎉 Aktive Giveaways", value=str(sum(1 for g in DATA["giveaways"].values() if not g.get("ended"))), inline=True)
    e.add_field(name="⏰ Erinnerungen", value=str(len(DATA["reminders"])), inline=True)
    e.set_thumbnail(url=interaction.guild.icon.url if interaction.guild.icon else None)
    await interaction.response.send_message(embed=e)


@bot.tree.command(name="warn", description="Verwarne einen User")
@app_commands.describe(user="User der verwarnt wird", grund="Grund der Verwarnung")
async def cmd_warn(interaction: discord.Interaction, user: discord.Member, grund: str = "Kein Grund angegeben"):
    if not is_privileged(interaction.user):
        await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
        return
    uid = str(user.id)
    if uid not in DATA.get("manual_warnings", {}):
        if "manual_warnings" not in DATA:
            DATA["manual_warnings"] = {}
        DATA["manual_warnings"][uid] = []
    DATA["manual_warnings"][uid].append({"grund": grund, "von": interaction.user.id, "at": datetime.datetime.utcnow().isoformat()})
    save_data(DATA)
    count = len(DATA["manual_warnings"][uid])
    try:
        await user.send(f"⚠️ Du wurdest auf **{interaction.guild.name}** verwarnt.\n**Grund:** {grund}\n**Verwarnung Nr.:** {count}")
    except discord.Forbidden:
        pass
    e = discord.Embed(title="⚠️ User verwarnt", description=f"**User:** {user.mention}\n**Grund:** {grund}\n**Verwarnung Nr.:** {count}", color=0xFFA500)
    await interaction.response.send_message(embed=e)
    await send_log(interaction.guild, log_embed("Manuelle Verwarnung", f"**User:** {user.mention}\n**Grund:** {grund}\n**Moderator:** {interaction.user.mention}\n**Nr.:** {count}", 0xFFA500, user))


@bot.tree.command(name="help", description="Zeigt alle Befehle")
async def cmd_help(interaction: discord.Interaction):
    e = discord.Embed(title="📖 Bot-Hilfe", description="Alle verfügbaren Befehle", color=0x5865F2)
    e.add_field(name="🎫 Tickets", value="`/ticket` — Ticket erstellen", inline=False)
    e.add_field(name="📊 Level", value="`/rank` — Rang anzeigen\n`/leaderboard` — Top 10", inline=False)
    e.add_field(name="🎉 Giveaway", value="`/giveaway` — Starte Giveaway *(Mod)*", inline=False)
    e.add_field(name="⏰ Reminder", value="`/remind` — Erinnerung setzen", inline=False)
    e.add_field(name="🎭 Rollen", value="`/reactionrole` — Reaktionsrolle *(Mod)*", inline=False)
    e.add_field(name="📦 Embed", value="`/embed` — Embed erstellen *(Mod)*", inline=False)
    e.add_field(name="⚠️ Moderation", value="`/warn` — User verwarnen *(Mod)*", inline=False)
    e.add_field(name="📊 Status", value="`/status` — Server-Übersicht", inline=False)
    e.set_footer(text="🛡️ Anti-Spam & Ping-Schutz laufen automatisch im Hintergrund")
    await interaction.response.send_message(embed=e, ephemeral=True)

# ══════════════════════════════════════════════════════════════
#  🚀  BOT-START
# ══════════════════════════════════════════════════════════════

@bot.event
async def on_ready():
    print(f"╔══════════════════════════════════════╗")
    print(f"║  ✅  {bot.user.name} ist online!      ")
    print(f"║  🌐  {len(bot.guilds)} Server          ")
    print(f"║  👥  {sum(g.member_count for g in bot.guilds)} User total")
    print(f"╚══════════════════════════════════════╝")

    # Slash-Commands registrieren
    try:
        synced = await bot.tree.sync()
        print(f"  📋  {len(synced)} Slash-Commands registriert")
    except Exception as e:
        print(f"  ❌  Sync-Fehler: {e}")

    # Persistente Views (Buttons funktionieren nach Neustart)
    bot.add_view(TicketCloseView())

    # Tasks starten
    giveaway_check.start()
    reminder_check.start()
    update_status.start()


if __name__ == "__main__":
    token = CONFIG["TOKEN"]
    if token == "DEIN_BOT_TOKEN_HIER":
        print("❌ Bitte trage deinen Bot-Token in CONFIG['TOKEN'] ein!")
    else:
        bot.run(token)
