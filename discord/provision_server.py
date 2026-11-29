"""
provision_server.py — Programmatically provision The Resonance Discord server.

Creates roles, categories, channels, permission overrides, and scheduled events
from server-config.json and events.json using discord.py.

Prerequisites:
  pip install discord.py python-dotenv

Env (.env):
  DISCORD_TOKEN   — Bot token (Developer Portal → Bot)
  GUILD_ID        — Target server ID (Developer Mode → right-click server)

Intents required (Developer Portal → Bot → Privileged Gateway Intents):
  - SERVER MEMBERS INTENT
  - MESSAGE CONTENT INTENT

Bot OAuth2 scopes:  bot, applications.commands
Bot permissions:    Administrator (provisioning needs full control)

Usage:
  python provision_server.py
"""

import asyncio
import json
import logging
import os
from pathlib import Path

import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("provision")

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))

BASE = Path(__file__).parent
CONFIG = json.loads((BASE / "server-config.json").read_text())
EVENTS = json.loads((BASE / "events.json").read_text())["events"]

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)


# ---------------------------------------------------------------------------
# Role helpers
# ---------------------------------------------------------------------------

PERMISSION_MAP = {
    "Administrator": discord.Permissions.administrator(),
    "ReadMessages": discord.Permissions(view_channel=True),
    "SendMessages": discord.Permissions(send_messages=True),
    "ReadMessageHistory": discord.Permissions(read_message_history=True),
    "Connect": discord.Permissions(connect=True),
    "Speak": discord.Permissions(speak=True),
    "UseExternalEmojis": discord.Permissions(use_external_emojis=True),
    "AddReactions": discord.Permissions(add_reactions=True),
    "ChangeNickname": discord.Permissions(change_nickname=True),
    "SendTTSMessages": discord.Permissions(send_tts_messages=True),
    "AttachFiles": discord.Permissions(attach_files=True),
    "EmbedLinks": discord.Permissions(embed_links=True),
    "MentionEveryone": discord.Permissions(mention_everyone=True),
    "ManageMessages": discord.Permissions(manage_messages=True),
    "KickMembers": discord.Permissions(kick_members=True),
    "BanMembers": discord.Permissions(ban_members=True),
    "TimeoutMembers": discord.Permissions(moderate_members=True),
    "ManageNicknames": discord.Permissions(manage_nicknames=True),
    "ManageRoles": discord.Permissions(manage_roles=True),
}


def perms_from_list(perms):
    p = discord.Permissions.none()
    for name in perms:
        if name in PERMISSION_MAP:
            p = p | PERMISSION_MAP[name]
    return p


async def ensure_roles(guild: discord.Guild):
    existing = {r.name: r for r in guild.roles}
    created = []

    for role_def in CONFIG["roles"]:
        name = role_def["name"]
        if name == "@everyone":
            continue

        if name in existing:
            logger.info("Role exists: %s", name)
            continue

        color_hex = role_def.get("color")
        color = discord.Color(int(color_hex.lstrip("#"), 16)) if color_hex else discord.Color.default()
        perms = perms_from_list(role_def.get("permissions", []))
        try:
            role = await guild.create_role(
                name=name,
                color=color,
                hoist=role_def.get("hoist", False),
                mentionable=role_def.get("mentionable", False),
                permissions=perms,
                reason="Provision The Resonance server roles",
            )
            created.append(role)
            logger.info("Created role: %s", name)
        except discord.Forbidden:
            logger.error("Missing permission to create role: %s", name)
        except discord.HTTPException as e:
            logger.error("Failed to create role %s: %s", name, e)

    # Order roles: highest first (Admin at top, @everyone at bottom)
    # Discord role order: position 0 = lowest. We set Admin highest.
    role_order = [
        "Admin", "Moderator", "Staff", "Contributor", "Subscriber",
        "Verified", "News Bot", "Source-Safe", "Muted",
    ]
    roles_to_move = []
    for idx, name in enumerate(role_order):
        r = guild.get_role_named(name) if hasattr(guild, "get_role_named") else discord.utils.get(guild.roles, name=name)
        if r:
            roles_to_move.append((r, len(role_order) - idx))

    try:
        await guild.edit_role_positions(
            roles_to_move,
            reason="Order Resonance roles by hierarchy",
        )
        logger.info("Role hierarchy ordered")
    except discord.Forbidden:
        logger.warning("Cannot edit role positions (need Manage Roles + hierarchy above roles)")

    return created


# ---------------------------------------------------------------------------
# Category & channel helpers
# ---------------------------------------------------------------------------

async def ensure_categories_and_channels(guild: discord.Guild):
    existing_cats = {c.name: c for c in guild.categories}
    existing_chans = {c.name: c for c in guild.channels}

    role_lookup = {r.name: r for r in guild.roles}

    for cat_def in CONFIG["categories"]:
        cat_name = cat_def["name"]
        if cat_name in existing_cats:
            category = existing_cats[cat_name]
            logger.info("Category exists: %s", cat_name)
        else:
            category = await guild.create_category(
                cat_name,
                position=cat_def.get("position", 999),
                reason="Provision The Resonance categories",
            )
            logger.info("Created category: %s", cat_name)

        for chan_def in cat_def.get("channels", []):
            chan_name = chan_def["name"]
            if chan_name in existing_chans:
                logger.info("Channel exists: %s", chan_name)
                continue

            overwrites = {}
            access = chan_def.get("access", "")
            for role_name in [r.strip() for r in access.split(",") if r.strip()]:
                role = role_lookup.get(role_name)
                if role:
                    if role_name == "@everyone":
                        overwrites[role] = discord.PermissionOverwrite(
                            view_channel=True, send_messages=False
                        )
                    else:
                        overwrites[role] = discord.PermissionOverwrite(
                            view_channel=True, send_messages=True
                        )

            # Default @everyone deny if no explicit access listed
            if not access:
                everyone = role_lookup.get("@everyone")
                if everyone:
                    overwrites[everyone] = discord.PermissionOverwrite(
                        view_channel=False, send_messages=False
                    )

            try:
                if chan_def["type"] == "voice":
                    await guild.create_voice_channel(
                        chan_name,
                        category=category,
                        topic=chan_def.get("topic", ""),
                        bitrate=chan_def.get("bitrate", 64000),
                        user_limit=chan_def.get("user_limit", 0),
                        overwrites=overwrites,
                        reason="Provision The Resonance channels",
                    )
                else:
                    await guild.create_text_channel(
                        chan_name,
                        category=category,
                        topic=chan_def.get("topic", ""),
                        slowmode_delay=chan_def.get("slowmode", 0),
                        nsfw=chan_def.get("nsfw", False),
                        overwrites=overwrites,
                        reason="Provision The Resonance channels",
                    )
                logger.info("Created channel: %s (category: %s)", chan_name, cat_name)
            except discord.Forbidden:
                logger.error("Cannot create channel: %s", chan_name)
            except discord.HTTPException as e:
                logger.error("Failed channel %s: %s", chan_name, e)

    # Apply channel overrides from config
    await apply_overrides(guild, role_lookup)


async def apply_overrides(guild: discord.Guild, role_lookup: dict):
    for override in CONFIG.get("channelOverrides", []):
        target_name = override.get("channel")
        cat_name = override.get("category")
        target = None

        if target_name:
            target = discord.utils.get(guild.channels, name=target_name)
        elif cat_name:
            category = discord.utils.get(guild.categories, name=cat_name)
            if category:
                target = category  # apply to all channels in category

        if not target:
            logger.warning("Override target not found: %s %s", cat_name, target_name)
            continue

        # If target is a category, apply to each channel in it
        targets = target.channels if isinstance(target, discord.CategoryChannel) else [target]

        for t in targets:
            for ow in override.get("overwrites", []):
                role = role_lookup.get(ow["role"])
                if not role:
                    continue

                # Simpler: build PermissionOverwrite directly
                allow_p = discord.Permissions.none()
                for n in ow.get("allow", []):
                    if n in PERMISSION_MAP:
                        allow_p = allow_p | PERMISSION_MAP[n]
                deny_p = discord.Permissions.none()
                for n in ow.get("deny", []):
                    if n in PERMISSION_MAP:
                        deny_p = deny_p | PERMISSION_MAP[n]

                try:
                    await t.set_permissions(
                        role,
                        overwrite=discord.PermissionOverwrite.from_pair(allow_p, deny_p),
                        reason="Apply channel overrides",
                    )
                    logger.info("Override set: %s <- %s", t.name, ow["role"])
                except discord.Forbidden:
                    logger.error("Cannot set permissions on %s for %s", t.name, ow["role"])
                except discord.HTTPException as e:
                    logger.error("Override failed %s/%s: %s", t.name, ow["role"], e)


# ---------------------------------------------------------------------------
# Scheduled events
# ---------------------------------------------------------------------------

CHANNEL_TYPE_MAP = {
    "voice": discord.VoiceChannel,
    "text": discord.TextChannel,
}

async def ensure_events(guild: discord.Guild):
    existing = {e.name: e for e in await guild.fetch_scheduled_events()}
    created = 0

    for ev in EVENTS:
        if ev["name"] in existing:
            logger.info("Event exists: %s", ev["name"])
            continue

        channel = discord.utils.get(guild.channels, name=ev["channel"])
        if not channel:
            logger.warning("Event channel not found: %s (event: %s)", ev["channel"], ev["name"])
            continue

        # Parse day/time into a future datetime
        start_at = parse_event_time(ev)
        if not start_at:
            logger.warning("Could not parse time for event: %s", ev["name"])
            continue

        channel_type = (
            discord.ScheduledEventChannelType.VOICE
            if isinstance(channel, discord.VoiceChannel)
            else discord.ScheduledEventChannelType.TEXT
        )

        try:
            await guild.create_scheduled_event(
                name=ev["name"],
                description=ev["description"],
                channel=channel,
                start_time=start_at,
                privacy_level=discord.ScheduledEventPrivacyLevel.guild_only,
                entity_type=discord.ScheduledEventEntityType.external,
                reason="Provision The Resonance scheduled events",
            )
            created += 1
            logger.info("Created event: %s at %s", ev["name"], start_at)
        except discord.Forbidden:
            logger.error("Cannot create scheduled event: %s", ev["name"])
        except discord.HTTPException as e:
            logger.error("Failed event %s: %s", ev["name"], e)

    return created


def parse_event_time(ev: dict):
    """Best-effort parse of recurrence/day/time into a future UTC datetime."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    day_map = {
        "Monday": 0, "Tuesday": 1, "Wednesday": 2, "Thursday": 3,
        "Friday": 4, "Saturday": 5, "Sunday": 6,
    }

    day_name = ev.get("day", "Monday")
    time_str = ev.get("time", "12:00")
    recurrence = ev.get("recurrence", "weekly")

    try:
        hour, minute = map(int, time_str.split(":"))
    except ValueError:
        return None

    target_wday = day_map.get(day_name, 0)
    days_ahead = (target_wday - now.weekday() + 7) % 7
    if days_ahead == 0 and now.hour >= hour:
        days_ahead = 7  # next week if time already passed today

    start = now.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=days_ahead)

    # Adjust for non-weekly recurrences (roughly)
    if recurrence == "monthly":
        pass  # keep as first upcoming weekday occurrence
    elif recurrence == "quarterly":
        pass
    elif recurrence == "as_needed":
        return None  # skip auto-creation; create manually when needed

    return start


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

@bot.event
async def on_ready():
    logger.info("Logged in as %s (ID: %s)", bot.user, bot.user.id)
    if not GUILD_ID:
        logger.error("GUILD_ID not set")
        await bot.close()
        return

    guild = bot.get_guild(GUILD_ID)
    if not guild:
        logger.error("Guild %s not found", GUILD_ID)
        await bot.close()
        return

    logger.info("Provisioning guild: %s", guild.name)

    await ensure_roles(guild)
    await ensure_categories_and_channels(guild)
    await ensure_events(guild)

    logger.info("Provisioning complete")
    await bot.close()


def main():
    if not TOKEN:
        logger.error("DISCORD_TOKEN not set")
        return
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
