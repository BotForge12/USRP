"""
╔══════════════════════════════════════════════════════════════╗
║           USRP / ERLC Discord Bot — Custom Build             ║
║  Ping-Schutz • Tickets • Welcome • ERLC Status • Spam-Guard  ║
╚══════════════════════════════════════════════════════════════╝
"""

import discord
from discord.ext import commands, tasks
from discord import app_commands
import aiohttp
import asyncio
import datetime
import json
import os
import time
from collections import defaultdict, deque

# ══════════════════════════════════════════════════════════════
#  ⚙️  KONFIGURATION — Hier alle IDs eintragen!
# ══════════════════════════════════════════════════════════════

CONFIG = {
    # ── Bot ───────────────────────────────────────────────────
    "TOKEN":     "DEIN_BOT_TOKEN",
    "ERLC_KEY":  "DEIN_ERLC_API_KEY",

    # ── YOLO — Diese User-ID darf NICHT gepingt werden ────────
    "PROTECTED_USER_IDS": [
        986001611006554162,   # YOLO
    ],

    # ── Rollen-IDs ────────────────────────────────────────────
    "ROLES": {
        "admin":         000000000000000001,   # <- Admin Rolle ID
        "support":       000000000000000002,   # <- Support Rolle ID
        "ping_exempt":   000000000000000003,   # <- Darf geschützte User pingen (z.B. Leitung)
        "auto_role":     000000000000000004,   # <- Wird bei Join vergeben (0 = deaktiviert)
    },

    # ── Channel-IDs ───────────────────────────────────────────
    "CHANNELS": {
        "log":              000000000000000010,  # Moderations-Log
        "welcome":          000000000000000011,  # Willkommens-Channel
        "erlc_status":      000000000000000012,  # ERLC Server-Status (wird automatisch aktualisiert)
        "announcements":    000000000000000013,  # Server-Öffnung/Schließung Ankündigungen
        "ticket_category":  000000000000000014,  # Kategorie-ID für Ticket-Channels
        "transcript":       000000000000000015,  # Ticket Transcripts
        "links":            000000000000000016,  # Link-Nachrichten landen hier (Standard)
    },

    # ── ERLC ──────────────────────────────────────────────────
    "ERLC": {
        "low_player_threshold":  10,   # Unter X Spieler → "Wenig Spieler" Nachricht
        "check_interval":        60,   # Sekunden zwischen Status-Updates
        "server_name":           "USRP Server",
    },

    # ── Anti-Spam ─────────────────────────────────────────────
    "ANTISPAM": {
        "max_messages":   3,    # 3 Nachrichten...
        "time_window":    5,    # ...in 5 Sekunden = Spam
        "delete_window":  60,   # Letzte 60 Sekunden löschen
    },

    # ── Ticket-Kategorien ─────────────────────────────────────
    "TICKET_CATEGORIES": [
        {"label": "🛠️ Support",        "value": "support",    "description": "Allgemeiner Support"},
        {"label": "🚔 Report",          "value": "report",     "description": "Spieler melden"},
        {"label": "💼 Bewerbung",       "value": "bewerbung",  "description": "Bewerbung einreichen"},
        {"label": "❓ Sonstiges",       "value": "sonstiges",  "description": "Sonstige Anliegen"},
    ],

    # ── Welcome ───────────────────────────────────────────────
    "WELCOME": {
        "title":       "👋 Willkommen auf dem Server!",
        "description": "Hey {mention}! Schön dass du da bist.\nDu bist unser **{count}.** Mitglied!\n\nLies dir die Regeln durch und viel Spaß! 🎮",
        "color":       0x2ECC71,
        "footer":      "USRP Community",
    },
}

# ══════════════════════════════════════════════════════════════
#  📁  DATENPERSISTENZ
# ══════════════════════════════════════════════════════════════

DATA_FILE = "data.json"

def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "tickets": {},
        "erlc_status_message": None,
        "server_open": False,
        "low_player_notified": False,
    }

def save_data(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

DATA = load_data()

# ══════════════════════════════════════════════════════════════
#  🤖  BOT SETUP
# ══════════════════════════════════════════════════════════════

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# In-Memory
spam_tracker: dict[int, deque] = defaultdict(deque)

# ══════════════════════════════════════════════════════════════
#  🛠️  HILFSFUNKTIONEN
# ══════════════════════════════════════════════════════════════

def is_admin(member: discord.Member) -> bool:
    admin_id   = CONFIG["ROLES"]["admin"]
    support_id = CONFIG["ROLES"]["support"]
    return (
        member.guild_permissions.administrator
        or any(r.id in (admin_id, support_id) for r in member.roles)
    )

def can_ping_protected(member: discord.Member) -> bool:
    """Darf dieser Member geschützte User pingen?"""
    exempt_id = CONFIG["ROLES"]["ping_exempt"]
    return (
        member.guild_permissions.administrator
        or is_admin(member)
        or any(r.id == exempt_id for r in member.roles)
    )

async def send_log(guild: discord.Guild, embed: discord.Embed):
    ch = guild.get_channel(CONFIG["CHANNELS"]["log"])
    if ch:
        try:
            await ch.send(embed=embed)
        except discord.Forbidden:
            pass

def make_log(title: str, desc: str, color: int = 0xFF6B6B, user: discord.Member = None) -> discord.Embed:
    e = discord.Embed(
        title=f"📋 {title}",
        description=desc,
        color=color,
        timestamp=datetime.datetime.now(datetime.timezone.utc)
    )
    if user:
        e.set_thumbnail(url=user.display_avatar.url)
        e.set_footer(text=f"ID: {user.id}")
    return e

# ══════════════════════════════════════════════════════════════
#  🚫  PING-SCHUTZ — YOLO & andere geschützte User
# ══════════════════════════════════════════════════════════════

@bot.listen("on_message")
async def ping_protection(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    if can_ping_protected(message.author):
        return

    protected_ids = set(CONFIG["PROTECTED_USER_IDS"])
    pinged_protected = [u for u in message.mentions if u.id in protected_ids]

    if not pinged_protected:
        return

    # Nachricht löschen
    try:
        await message.delete()
    except discord.Forbidden:
        pass

    names = ", ".join(f"**{u.display_name}**" for u in pinged_protected)
    try:
        warn = await message.channel.send(
            f"🚫 {message.author.mention} — Du darfst {names} nicht pingen!",
            delete_after=7
        )
    except discord.Forbidden:
        pass

    await send_log(message.guild, make_log(
        "Ping-Verstoß",
        f"**Von:** {message.author.mention}\n"
        f"**Channel:** {message.channel.mention}\n"
        f"**Geschützte User gepingt:** {names}",
        0xFFA500, message.author
    ))

# ══════════════════════════════════════════════════════════════
#  🛡️  ANTI-SPAM — 3 Nachrichten in 5 Sekunden
# ══════════════════════════════════════════════════════════════

@bot.listen("on_message")
async def anti_spam(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    if is_admin(message.author):
        return

    cfg  = CONFIG["ANTISPAM"]
    uid  = message.author.id
    now  = time.time()
    q    = spam_tracker[uid]

    q.append(now)
    # Alte Einträge bereinigen
    while q and now - q[0] > cfg["time_window"]:
        q.popleft()

    if len(q) < cfg["max_messages"]:
        return

    # ── Spam erkannt ──────────────────────────────────────────
    q.clear()
    cutoff  = now - cfg["delete_window"]
    deleted = 0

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

    try:
        await message.channel.send(
            f"🛡️ {message.author.mention} — Spam erkannt! **{deleted} Nachrichten** der letzten Minute wurden gelöscht.",
            delete_after=8
        )
    except discord.Forbidden:
        pass

    await send_log(message.guild, make_log(
        "Spam erkannt",
        f"**User:** {message.author.mention}\n"
        f"**Channel:** {message.channel.mention}\n"
        f"**Gelöscht:** {deleted} Nachrichten (letzte 60s)",
        0xFF6B6B, message.author
    ))

# ══════════════════════════════════════════════════════════════
#  🎫  TICKET-SYSTEM
# ══════════════════════════════════════════════════════════════

class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=c["label"], value=c["value"], description=c["description"])
            for c in CONFIG["TICKET_CATEGORIES"]
        ]
        super().__init__(placeholder="📂 Kategorie auswählen...", options=options)

    async def callback(self, interaction: discord.Interaction):
        guild    = interaction.guild
        user     = interaction.user
        category = guild.get_channel(CONFIG["CHANNELS"]["ticket_category"])
        cat_val  = self.values[0]
        cat_label = next(c["label"] for c in CONFIG["TICKET_CATEGORIES"] if c["value"] == cat_val)

        # Doppeltes Ticket prüfen
        for ch in guild.text_channels:
            if ch.topic and str(user.id) in ch.topic and "ticket" in ch.name:
                await interaction.response.send_message(
                    "❌ Du hast bereits ein offenes Ticket!", ephemeral=True
                )
                return

        # Berechtigungen
        overwrites = {
            guild.default_role:                           discord.PermissionOverwrite(view_channel=False),
            user:                                         discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me:                                     discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        support = guild.get_role(CONFIG["ROLES"]["support"])
        admin   = guild.get_role(CONFIG["ROLES"]["admin"])
        if support: overwrites[support] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        if admin:   overwrites[admin]   = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        safe_name = f"ticket-{user.name.lower().replace(' ', '-')}-{cat_val}"[:100]
        ch = await guild.create_text_channel(
            safe_name,
            category=category,
            overwrites=overwrites,
            topic=f"Ticket | user:{user.id} | {cat_label}"
        )

        DATA["tickets"][str(ch.id)] = {
            "user_id":    user.id,
            "category":   cat_label,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "status":     "open"
        }
        save_data(DATA)

        e = discord.Embed(
            title=f"🎫 {cat_label}",
            description=f"Willkommen {user.mention}!\n\nBeschreibe dein Anliegen so detailliert wie möglich.\nDas Team meldet sich so bald wie möglich.",
            color=0x5865F2,
            timestamp=datetime.datetime.now(datetime.timezone.utc)
        )
        e.set_footer(text=f"Ticket-ID: {ch.id}")
        await ch.send(embed=e, view=TicketControlView())
        await interaction.response.send_message(f"✅ Ticket erstellt: {ch.mention}", ephemeral=True)

        await send_log(guild, make_log(
            "Ticket erstellt",
            f"**User:** {user.mention}\n**Channel:** {ch.mention}\n**Kategorie:** {cat_label}",
            0x57F287
        ))


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🔒 Schließen", style=discord.ButtonStyle.danger, custom_id="ticket_close")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        ch     = interaction.channel
        ticket = DATA["tickets"].get(str(ch.id))
        if not ticket:
            await interaction.response.send_message("❌ Kein Ticket.", ephemeral=True)
            return
        if not is_admin(interaction.user) and interaction.user.id != ticket["user_id"]:
            await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
            return

        await interaction.response.send_message("📝 Ticket wird geschlossen...")

        # Transcript
        tr_ch = interaction.guild.get_channel(CONFIG["CHANNELS"]["transcript"])
        if tr_ch:
            msgs  = [m async for m in ch.history(limit=500, oldest_first=True)]
            lines = [
                f"[{m.created_at.strftime('%d.%m.%Y %H:%M')}] {m.author.display_name}: {m.clean_content}"
                for m in msgs if not m.author.bot and m.clean_content
            ]
            import io
            file = discord.File(
                fp=io.StringIO("\n".join(lines)),
                filename=f"transcript_{ch.name}.txt"
            )
            te = discord.Embed(
                title="📜 Transcript",
                description=f"**Channel:** {ch.name}\n**Kategorie:** {ticket.get('category','?')}",
                color=0x5865F2
            )
            await tr_ch.send(embed=te, file=file)

        DATA["tickets"][str(ch.id)]["status"] = "closed"
        save_data(DATA)

        await send_log(interaction.guild, make_log(
            "Ticket geschlossen",
            f"**Channel:** {ch.name}\n**Geschlossen von:** {interaction.user.mention}",
            0xFF6B6B
        ))
        await asyncio.sleep(3)
        await ch.delete(reason="Ticket geschlossen")


class TicketOpenView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())


# ══════════════════════════════════════════════════════════════
#  👋  WELCOME-SYSTEM
# ══════════════════════════════════════════════════════════════

@bot.event
async def on_member_join(member: discord.Member):
    # Auto-Rolle
    ar = CONFIG["ROLES"].get("auto_role", 0)
    if ar:
        role = member.guild.get_role(ar)
        if role:
            try:
                await member.add_roles(role, reason="Auto-Rolle")
            except discord.Forbidden:
                pass

    ch = member.guild.get_channel(CONFIG["CHANNELS"]["welcome"])
    if not ch:
        return

    cfg = CONFIG["WELCOME"]
    e = discord.Embed(
        title=cfg["title"],
        description=cfg["description"].format(
            mention=member.mention,
            count=member.guild.member_count
        ),
        color=cfg["color"],
        timestamp=datetime.datetime.now(datetime.timezone.utc)
    )
    e.set_thumbnail(url=member.display_avatar.url)
    e.set_image(url=member.display_avatar.url)
    e.set_footer(text=cfg["footer"])
    await ch.send(embed=e)

    await send_log(member.guild, make_log(
        "Member beigetreten",
        f"**User:** {member.mention}\n**Account:** {discord.utils.format_dt(member.created_at, 'R')}",
        0x57F287, member
    ))

@bot.event
async def on_member_remove(member: discord.Member):
    await send_log(member.guild, make_log(
        "Member verlassen",
        f"**User:** {member.name}\n**War dabei seit:** {discord.utils.format_dt(member.joined_at, 'R') if member.joined_at else '?'}",
        0xFF6B6B, member
    ))

# ══════════════════════════════════════════════════════════════
#  🎮  ERLC — Server Status & Automatische Nachrichten
# ══════════════════════════════════════════════════════════════

async def fetch_erlc() -> dict | None:
    """Holt ERLC Server-Daten über die offizielle API."""
    url     = "https://api.erlc.us/server"
    headers = {"Authorization": CONFIG["ERLC_KEY"]}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status == 200:
                    return await r.json()
    except Exception:
        pass
    return None

def build_status_embed(data: dict | None) -> discord.Embed:
    if not data:
        e = discord.Embed(
            title="🔴 ERLC Server — Offline / Nicht erreichbar",
            color=0xFF6B6B,
            timestamp=datetime.datetime.now(datetime.timezone.utc)
        )
        e.set_footer(text="Zuletzt aktualisiert")
        return e

    players      = data.get("CurrentPlayers", 0)
    max_players  = data.get("MaxPlayers", 0)
    queue        = data.get("Queue", 0)
    server_name  = data.get("Name", CONFIG["ERLC"]["server_name"])
    join_key     = data.get("JoinKey", "—")

    pct   = int((players / max_players * 100)) if max_players else 0
    bar_f = int(pct / 5)
    bar   = "█" * bar_f + "░" * (20 - bar_f)

    if players == 0:
        status_icon = "🔴"
        status_text = "Leer"
        color       = 0x95A5A6
    elif players < CONFIG["ERLC"]["low_player_threshold"]:
        status_icon = "🟡"
        status_text = "Wenig Spieler"
        color       = 0xF39C12
    elif pct >= 90:
        status_icon = "🔴"
        status_text = "Fast voll"
        color       = 0xFF6B6B
    else:
        status_icon = "🟢"
        status_text = "Online"
        color       = 0x2ECC71

    e = discord.Embed(
        title=f"{status_icon} {server_name}",
        color=color,
        timestamp=datetime.datetime.now(datetime.timezone.utc)
    )
    e.add_field(name="👥 Spieler",   value=f"**{players}** / {max_players}", inline=True)
    e.add_field(name="📊 Status",    value=status_text,                       inline=True)
    e.add_field(name="⏳ Queue",     value=f"**{queue}**",                    inline=True)
    e.add_field(name="🔑 Join Key",  value=f"`{join_key}`",                   inline=True)
    e.add_field(name="📈 Auslastung",value=f"`{bar}` {pct}%",                 inline=False)
    e.set_footer(text="Automatisch aktualisiert")
    return e

@tasks.loop(seconds=60)
async def erlc_status_loop():
    """Aktualisiert den Status-Channel und sendet Benachrichtigungen."""
    await bot.wait_until_ready()

    data = await fetch_erlc()

    # ── Status-Nachricht aktualisieren ────────────────────────
    for guild in bot.guilds:
        ch = guild.get_channel(CONFIG["CHANNELS"]["erlc_status"])
        if not ch:
            continue

        embed = build_status_embed(data)
        msg_id = DATA.get("erlc_status_message")

        if msg_id:
            try:
                msg = await ch.fetch_message(msg_id)
                await msg.edit(embed=embed)
            except (discord.NotFound, discord.Forbidden):
                msg = await ch.send(embed=embed)
                DATA["erlc_status_message"] = msg.id
                save_data(DATA)
        else:
            msg = await ch.send(embed=embed)
            DATA["erlc_status_message"] = msg.id
            save_data(DATA)

        if not data:
            continue

        players = data.get("CurrentPlayers", 0)
        ann_ch  = guild.get_channel(CONFIG["CHANNELS"]["announcements"])
        if not ann_ch:
            continue

        low_thresh = CONFIG["ERLC"]["low_player_threshold"]

        # ── Server-Öffnung: War leer, jetzt Spieler drauf ─────
        was_open = DATA.get("server_open", False)
        if not was_open and players > 0:
            DATA["server_open"]           = True
            DATA["low_player_notified"]   = False
            save_data(DATA)
            e = discord.Embed(
                title="🟢 Server geöffnet!",
                description=f"Der ERLC Server ist jetzt **online** mit **{players} Spielern**!\n\n🔑 Tritt jetzt bei!",
                color=0x2ECC71,
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ann_ch.send(embed=e)

        # ── Server-Schließung: War offen, jetzt leer ──────────
        elif was_open and players == 0:
            DATA["server_open"]         = False
            DATA["low_player_notified"] = False
            save_data(DATA)
            e = discord.Embed(
                title="🔴 Server geschlossen",
                description="Der ERLC Server ist aktuell **offline / leer**.",
                color=0xFF6B6B,
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ann_ch.send(embed=e)

        # ── Wenig Spieler Warnung ─────────────────────────────
        elif 0 < players < low_thresh and not DATA.get("low_player_notified"):
            DATA["low_player_notified"] = True
            save_data(DATA)
            e = discord.Embed(
                title="🟡 Wenig Spieler!",
                description=f"Aktuell sind nur **{players} Spieler** auf dem Server.\nKomm vorbei und unterstütze den Server! 🎮",
                color=0xF39C12,
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ann_ch.send(embed=e)

        # Reset des low-player Flags wenn genug Spieler da
        elif players >= low_thresh and DATA.get("low_player_notified"):
            DATA["low_player_notified"] = False
            save_data(DATA)

# ══════════════════════════════════════════════════════════════
#  📨  LINK-NACHRICHTEN COMMAND
# ══════════════════════════════════════════════════════════════

@bot.tree.command(name="nachricht", description="Sendet eine formatierte Nachricht mit Link in einen Channel")
@app_commands.describe(
    titel="Titel der Nachricht",
    text="Inhalt / Beschreibung",
    link="URL (z.B. https://...)",
    link_text="Text des Links (z.B. 'Hier klicken')",
    channel="Ziel-Channel (leer = Standard Link-Channel)",
    farbe="Hex-Farbe z.B. #2ECC71 (optional)"
)
async def cmd_nachricht(
    interaction: discord.Interaction,
    titel: str,
    text: str,
    link: str,
    link_text: str = "🔗 Hier klicken",
    channel: discord.TextChannel = None,
    farbe: str = "#5865F2"
):
    if not is_admin(interaction.user):
        await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
        return

    try:
        color = int(farbe.replace("#", ""), 16)
    except ValueError:
        color = 0x5865F2

    if not link.startswith(("http://", "https://")):
        await interaction.response.send_message("❌ Ungültiger Link! Muss mit http:// oder https:// beginnen.", ephemeral=True)
        return

    target = channel or interaction.guild.get_channel(CONFIG["CHANNELS"]["links"])
    if not target:
        target = interaction.channel

    e = discord.Embed(
        title=titel,
        description=f"{text}\n\n[{link_text}]({link})",
        color=color,
        timestamp=datetime.datetime.now(datetime.timezone.utc)
    )
    e.set_footer(text=f"Gesendet von {interaction.user.display_name}")

    try:
        await target.send(embed=e)
        await interaction.response.send_message(f"✅ Nachricht in {target.mention} gesendet!", ephemeral=True)
    except discord.Forbidden:
        await interaction.response.send_message(f"❌ Keine Berechtigung in {target.mention}.", ephemeral=True)

    await send_log(interaction.guild, make_log(
        "Link-Nachricht gesendet",
        f"**Von:** {interaction.user.mention}\n**Channel:** {target.mention}\n**Link:** {link}",
        0x3498DB
    ))

# ══════════════════════════════════════════════════════════════
#  🔧  ADMIN COMMANDS
# ══════════════════════════════════════════════════════════════

@bot.tree.command(name="ticket_panel", description="Sendet das Ticket-Panel in diesen Channel")
async def cmd_ticket_panel(interaction: discord.Interaction):
    if not is_admin(interaction.user):
        await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
        return

    e = discord.Embed(
        title="🎫 Support Ticket",
        description="Benötigst du Hilfe? Öffne ein Ticket!\n\nWähle unten die passende Kategorie aus.",
        color=0x5865F2
    )
    await interaction.channel.send(embed=e, view=TicketOpenView())
    await interaction.response.send_message("✅ Panel gesendet!", ephemeral=True)


@bot.tree.command(name="erlc", description="Zeigt den aktuellen ERLC Server-Status")
async def cmd_erlc(interaction: discord.Interaction):
    await interaction.response.defer()
    data  = await fetch_erlc()
    embed = build_status_embed(data)
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="warn", description="Verwarne einen User")
@app_commands.describe(user="User der verwarnt wird", grund="Grund")
async def cmd_warn(interaction: discord.Interaction, user: discord.Member, grund: str = "Kein Grund angegeben"):
    if not is_admin(interaction.user):
        await interaction.response.send_message("❌ Keine Berechtigung.", ephemeral=True)
        return

    try:
        await user.send(
            f"⚠️ Du wurdest auf **{interaction.guild.name}** verwarnt.\n**Grund:** {grund}"
        )
        dm_sent = True
    except discord.Forbidden:
        dm_sent = False

    e = discord.Embed(
        title="⚠️ Verwarnung",
        description=f"**User:** {user.mention}\n**Grund:** {grund}\n**DM gesendet:** {'✅' if dm_sent else '❌ (DMs deaktiviert)'}",
        color=0xFFA500,
        timestamp=datetime.datetime.now(datetime.timezone.utc)
    )
    await interaction.response.send_message(embed=e)
    await send_log(interaction.guild, make_log(
        "Verwarnung",
        f"**User:** {user.mention}\n**Grund:** {grund}\n**Moderator:** {interaction.user.mention}",
        0xFFA500, user
    ))


@bot.tree.command(name="geschuetzte_user", description="Zeigt alle geschützten User (nicht pingbar)")
async def cmd_protected(interaction: discord.Interaction):
    ids   = CONFIG["PROTECTED_USER_IDS"]
    lines = []
    for uid in ids:
        member = interaction.guild.get_member(uid)
        lines.append(f"• {member.mention if member else f'<@{uid}>'} (`{uid}`)")

    e = discord.Embed(
        title="🚫 Geschützte User (nicht pingbar)",
        description="\n".join(lines) if lines else "Keine",
        color=0xFF6B6B
    )
    await interaction.response.send_message(embed=e, ephemeral=True)


@bot.tree.command(name="help", description="Zeigt alle Befehle")
async def cmd_help(interaction: discord.Interaction):
    e = discord.Embed(title="📖 Bot Befehle", color=0x5865F2)
    e.add_field(name="🎫 /ticket_panel",        value="Ticket-Panel senden *(Admin)*",              inline=False)
    e.add_field(name="📨 /nachricht",            value="Link+Nachricht in Channel senden *(Admin)*", inline=False)
    e.add_field(name="🎮 /erlc",                 value="ERLC Server-Status abrufen",                 inline=False)
    e.add_field(name="⚠️ /warn",                 value="User verwarnen *(Admin)*",                   inline=False)
    e.add_field(name="🚫 /geschuetzte_user",     value="Nicht-pingbare User anzeigen *(Admin)*",     inline=False)
    e.add_field(name="❓ /help",                 value="Diese Hilfe",                                inline=False)
    e.set_footer(text="🛡️ Anti-Spam & Ping-Schutz laufen automatisch")
    await interaction.response.send_message(embed=e, ephemeral=True)

# ══════════════════════════════════════════════════════════════
#  📜  LOGGING — Gelöschte Nachrichten
# ══════════════════════════════════════════════════════════════

@bot.event
async def on_message_delete(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    if not (message.content or message.attachments):
        return
    await send_log(message.guild, make_log(
        "Nachricht gelöscht",
        f"**Autor:** {message.author.mention}\n**Channel:** {message.channel.mention}\n"
        f"**Inhalt:**\n```{message.content[:800] or '[kein Text]'}```",
        0xFFA500, message.author
    ))

# ══════════════════════════════════════════════════════════════
#  🚀  START
# ══════════════════════════════════════════════════════════════

@bot.event
async def on_ready():
    print(f"╔══════════════════════════════════════╗")
    print(f"║  ✅  {bot.user.name} ist online!")
    print(f"║  🌐  {len(bot.guilds)} Server")
    print(f"╚══════════════════════════════════════╝")

    try:
        synced = await bot.tree.sync()
        print(f"  📋  {len(synced)} Commands registriert")
    except Exception as ex:
        print(f"  ❌  Sync Fehler: {ex}")

    # Persistente Views registrieren (Buttons nach Neustart)
    bot.add_view(TicketControlView())
    bot.add_view(TicketOpenView())

    # ERLC Loop starten
    if not erlc_status_loop.is_running():
        erlc_status_loop.start()

    await bot.change_presence(
        activity=discord.Activity(type=discord.ActivityType.watching, name="ERLC Server 🎮")
    )


if __name__ == "__main__":
    token = CONFIG["TOKEN"]
    if "DEIN" in token:
        print("❌ Bitte Token in CONFIG['TOKEN'] eintragen!")
    else:
        bot.run(token)
