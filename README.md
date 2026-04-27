# 🤖 Advanced Discord Bot — Installations-Anleitung

## ⚡ Schnellstart

```bash
pip install discord.py
python bot.py
```

---

## 🔧 Einrichtung (Schritt für Schritt)

### 1. Bot erstellen
1. Gehe zu https://discord.com/developers/applications
2. Klicke **"New Application"** → Name eingeben
3. Links auf **"Bot"** klicken → **"Add Bot"**
4. Token kopieren (einmalig sichtbar!)

### 2. Bot-Berechtigungen
Unter **"Bot"** folgende Intents aktivieren:
- ✅ `PRESENCE INTENT`
- ✅ `SERVER MEMBERS INTENT`
- ✅ `MESSAGE CONTENT INTENT`

### 3. Bot einladen
Unter **OAuth2 → URL Generator**:
- Scopes: `bot`, `applications.commands`
- Permissions: `Administrator` (oder einzeln setzen)
- URL öffnen → Server auswählen

### 4. Konfiguration in `bot.py`

Öffne `bot.py` und passe den `CONFIG`-Block an:

```python
CONFIG = {
    "TOKEN": "DEIN_TOKEN_HIER",   # ← Pflicht!
    
    "ROLES": {
        "admin":           ID,   # Rechtsklick auf Rolle → ID kopieren
        "support":         ID,
        "ping_protected":  ID,   # Diese Rolle darf nicht gepingt werden
    },
    
    "CHANNELS": {
        "log":             ID,   # Alle Logs landen hier
        "welcome":         ID,   # Willkommen-Nachrichten
        "ticket_category": ID,   # Kategorie (nicht Channel!) für Tickets
        "transcript":      ID,   # Ticket-Transcripts
    },
}
```

**IDs kopieren:** Discord-Einstellungen → Erscheinungsbild → Entwicklermodus aktivieren → Rechtsklick auf Rolle/Channel

---

## 📋 Feature-Übersicht

| System | Beschreibung | Konfiguration |
|--------|-------------|---------------|
| 🛡️ Anti-Spam | Erkennt Spam, löscht Nachrichten, Timeout | `ANTISPAM` |
| 🚫 Ping-Schutz | Blockiert Pings auf geschützte Rollen | `PING_PROTECTION` |
| 🎫 Tickets | Button → Kategorie → privater Channel | `TICKETS` |
| 👋 Welcome | Embed bei Join + Auto-Rolle | `WELCOME` |
| 📦 Embeds | /embed → Modal → Channel wählen | — |
| 📊 Level | XP pro Nachricht, Level-Ups, Leaderboard | `LEVEL` |
| 🎉 Giveaways | Timer-basiert, automatische Ziehung | — |
| ⏰ Reminder | Persönliche Erinnerungen | — |
| 🎭 Reaktionsrollen | Emoji → Rolle automatisch vergeben | — |
| 📜 Logging | Alle Aktionen in Log-Channel | — |

---

## 🎮 Slash-Commands

| Command | Beschreibung | Rechte |
|---------|-------------|--------|
| `/ticket` | Ticket erstellen | Alle |
| `/rank [user]` | Level & XP anzeigen | Alle |
| `/leaderboard` | Top 10 nach XP | Alle |
| `/remind <zeit> <text>` | Erinnerung setzen (30m, 2h, 1d) | Alle |
| `/status` | Server-Übersicht | Alle |
| `/help` | Alle Befehle | Alle |
| `/embed` | Embed-Builder öffnen | Mod |
| `/warn <user> [grund]` | User verwarnen | Mod |
| `/giveaway <dauer> <gewinner> <preis>` | Giveaway starten | Mod |
| `/reactionrole <text> <emoji> <rolle>` | Reaktionsrolle | Mod |

---

## 🛡️ Anti-Spam Details

```python
"ANTISPAM": {
    "max_messages":    5,    # 5 Nachrichten...
    "time_window":     5,    # ...in 5 Sekunden = Spam
    "delete_window":  60,    # Löscht Nachrichten der letzten 60s
    "warn_threshold":  2,    # Nach 2 Warnungen → Timeout
    "timeout_duration": 300  # 5 Minuten Timeout
}
```

Ignoriert automatisch: Admin, Support, Administratoren

---

## 🚫 Ping-Schutz Details

Schützt User mit der `ping_protected` Rolle vor Pings.
Optionen:
- `block_everyone: True` → @everyone/@here blockieren
- `block_here: True` → @here blockieren

---

## 📁 Datei-Struktur

```
discord-bot/
├── bot.py          ← Hauptdatei (alles drin)
├── requirements.txt
├── README.md
└── bot_data.json   ← Wird automatisch erstellt (Tickets, Level, etc.)
```

---

## ❓ Häufige Probleme

**Bot reagiert nicht auf Slash-Commands:**
→ Warte 1-2 Minuten nach Start (Sync dauert)
→ Commands neu syncen: Bot neu starten

**Bot kann keine Nachrichten löschen:**
→ Bot-Rolle muss höher als andere Rollen sein
→ Permission `Manage Messages` fehlt

**Ticket-Channel wird nicht erstellt:**
→ `ticket_category` muss eine **Kategorie**-ID sein, nicht Channel-ID
→ Bot braucht `Manage Channels` Permission

**Anti-Spam löscht zu viele Nachrichten:**
→ `max_messages` oder `time_window` erhöhen
