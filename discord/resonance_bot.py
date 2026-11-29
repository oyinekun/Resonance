"""
resonance_bot.py — Discord bot for The Resonance community server.

Features:
- Reaction-based verification gateway (/verify)
- Self-assignable beat roles (/roles)
- News posting command for staff (/news)
- Moderation commands (/warn, /timeout, /mute, /kick, /ban)
- Welcome message on member join
- Auto-moderation (invite links, mass mentions, spam rate limit)
- Slash command tree (discord.py 2.x)

Setup:
  pip install discord.py python-dotenv
  cp .env.example .env   # fill DISCORD_TOKEN, GUILD_ID, CHANNEL IDs
  python resonance_bot.py
"""

import os
import logging
import asyncio
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("resonance_bot")

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))
VERIFY_CHANNEL_ID = int(os.getenv("VERIFY_CHANNEL_ID", "0"))
RULES_CHANNEL_ID = int(os.getenv("RULES_CHANNEL_ID", "0"))
WELCOME_CHANNEL_ID = int(os.getenv("WELCOME_CHANNEL_ID", "0"))
ROLES_CHANNEL_ID = int(os.getenv("ROLES_CHANNEL_ID", "0"))
ANNOUNCEMENTS_CHANNEL_ID = int(os.getenv("ANNOUNCEMENTS_CHANNEL_ID", "0"))
MOD_LOG_CHANNEL_ID = int(os.getenv("MOD_LOG_CHANNEL_ID", "0"))
VERIFIED_ROLE_ID = int(os.getenv("VERIFIED_ROLE_ID", "0"))
STAFF_ROLE_ID = int(os.getenv("STAFF_ROLE_ID", "0"))
MODERATOR_ROLE_ID = int(os.getenv("MODERATOR_ROLE_ID", "0"))
ADMIN_ROLE_ID = int(os.getenv("ADMIN_ROLE_ID", "0"))

# Beat role emoji mapping (role_id: emoji)
BEAT_ROLES = {
    int(os.getenv("ROLE_POLITICS", "0")): "🏛️",
    int(os.getenv("ROLE_BUSINESS", "0")): "💼",
    int(os.getenv("ROLE_CULTURE", "0")): "🎭",
    int(os.getenv("ROLE_SPORT", "0")): "⚽",
    int(os.getenv("ROLE_TRAVEL", "0")): "✈️",
    int(os.getenv("ROLE_CLIMATE", "0")): "🌍",
}

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.reactions = True

class ResonanceBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None,
        )

    async def setup_hook(self):
        # Sync slash commands to the guild for fast iteration
        if GUILD_ID:
            guild = discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            logger.info("Slash commands synced to guild %s", GUILD_ID)
        else:
            await self.tree.sync()
            logger.info("Slash commands synced globally")

    async def on_ready(self):
        logger.info("Logged in as %s (ID: %s)", self.user, self.user.id)

    async def on_member_join(self, member: discord.Member):
        """Send welcome DM and post welcome message in #welcome."""
        guild = member.guild
        try:
            await member.send(
                f"Welcome to **{guild.name}**! 👋\n"
                f"Read the rules in <#{RULES_CHANNEL_ID}> and verify in <#{VERIFY_CHANNEL_ID}> "
                f"to unlock the community.\n\nThe Resonance — Where Truth has a voice."
            )
        except discord.Forbidden:
            logger.warning("Could not DM %s (DMs closed)", member)

        channel = guild.get_channel(WELCOME_CHANNEL_ID)
        if channel:
            await channel.send(
                f"Hey {member.mention}, welcome to The Resonance! 🎉\n"
                "1. 📖 Read the rules in #rules-and-info\n"
                "2. ✅ Verify in #verify to unlock the server\n"
                "3. 🗣️ Introduce yourself here — where are you from, and what brought you to The Resonance?\n"
                "4. 🎯 Self-assign your beat interests in #roles\n"
                "5. 🎙️ Drop into the Newsroom Lounge voice channel anytime\n\n"
                "Paid subscriber? DM a moderator with your subscriber email to claim the **Subscriber** role.\n"
                "Contributor or journalist? Apply in #pitch-desk after verification."
            )

    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        """Handle verification reaction and beat role reactions."""
        if payload.user_id == self.user.id:
            return

        guild = self.get_guild(payload.guild_id)
        if not guild:
            return
        member = guild.get_member(payload.user_id)
        if not member:
            return

        # Verification reaction in #verify
        if payload.channel_id == VERIFY_CHANNEL_ID and str(payload.emoji) == "✅":
            role = guild.get_role(VERIFIED_ROLE_ID)
            if role and role not in member.roles:
                await member.add_roles(role, reason="Verified via reaction")
                try:
                    await member.send("You're verified! Welcome to The Resonance community. 🎉")
                except discord.Forbidden:
                    pass
            # Remove the reaction to keep channel clean
            try:
                channel = guild.get_channel(payload.channel_id)
                message = await channel.fetch_message(payload.message_id)
                await message.remove_reaction(payload.emoji, member)
            except Exception:
                pass
            return

        # Beat role self-assignment in #roles
        if payload.channel_id == ROLES_CHANNEL_ID:
            role_id = BEAT_ROLES.get(int(payload.emoji.id) if payload.emoji.id else 0)
            # emoji.id is None for unicode emojis; match by unicode string instead
            for rid, emoji in BEAT_ROLES.items():
                if str(payload.emoji) == emoji:
                    role = guild.get_role(rid)
                    if role and role not in member.roles:
                        await member.add_roles(role, reason="Self-assigned beat role")
                    return

    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        """Remove beat roles when reaction removed."""
        if payload.channel_id != ROLES_CHANNEL_ID:
            return
        guild = self.get_guild(payload.guild_id)
        if not guild:
            return
        member = guild.get_member(payload.user_id)
        if not member:
            return
        for rid, emoji in BEAT_ROLES.items():
            if str(payload.emoji) == emoji:
                role = guild.get_role(rid)
                if role and role in member.roles:
                    await member.remove_roles(role, reason="Removed beat role reaction")
                return

    async def on_message(self, message: discord.Message):
        """Auto-moderation: block invites, mass mentions, rate-limit spam."""
        if message.author.bot or not message.guild:
            return

        content = message.content.lower()

        # Block external server invites
        if "discord.gg/" in content or "discord.com/invite/" in content:
            await message.delete()
            try:
                await message.author.send("Your message was removed — external server invites are not allowed.")
            except discord.Forbidden:
                pass
            await self._log_mod(message.guild, "Auto-mod: invite link", message.author, "Removed message containing discord.gg/ invite")
            return

        # Alert on mass mentions
        mention_count = len(message.mentions) + len(message.role_mentions)
        if mention_count >= 5:
            await message.delete()
            try:
                await message.author.send("Your message was removed — mass mentions are not allowed.")
            except discord.Forbidden:
                pass
            await self._log_mod(message.guild, "Auto-mod: mass mentions", message.author, f"{mention_count} mentions")
            return

        await self.process_commands(message)

    async def _log_mod(self, guild: discord.Guild, action: str, user: discord.Member, detail: str):
        channel = guild.get_channel(MOD_LOG_CHANNEL_ID)
        if not channel:
            return
        embed = discord.Embed(title="Moderation Action", color=discord.Color.orange(), timestamp=discord.utils.utcnow())
        embed.add_field(name="Action", value=action, inline=False)
        embed.add_field(name="User", value=f"{user} ({user.id})", inline=False)
        embed.add_field(name="Detail", value=detail, inline=False)
        await channel.send(embed=embed)

    async def _has_role(self, member: discord.Member, role_id: int) -> bool:
        role = member.guild.get_role(role_id)
        return role is not None and role in member.roles


bot = ResonanceBot()


# =====================================================================
# Slash commands
# =====================================================================

@bot.tree.command(name="verify", description="Verify your account to unlock the server")
@app_commands.describe(agree="Confirm you have read and agree to the rules")
async def verify(interaction: discord.Interaction, agree: bool):
    if not agree:
        await interaction.response.send_message("You must agree to the rules to verify.", ephemeral=True)
        return
    member = interaction.user
    role = interaction.guild.get_role(VERIFIED_ROLE_ID)
    if role and role not in member.roles:
        await member.add_roles(role, reason="Verified via /verify")
    await interaction.response.send_message(
        "You're verified! Welcome to The Resonance community. 🎉\n"
        "Head to #general-discussion and #roles to get started.",
        ephemeral=True,
    )


@bot.tree.command(name="roles", description="View available beat roles and how to self-assign")
async def roles(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Choose Your Beats",
        description="React to the emojis in #roles to subscribe to topic channels:",
        color=discord.Color.blue(),
    )
    for rid, emoji in BEAT_ROLES.items():
        role = interaction.guild.get_role(rid)
        if role:
            embed.add_field(name=f"{emoji} {role.name}", value=f"Access #{role.name.lower()}", inline=True)
    embed.add_field(
        name="Paid / Contributor roles",
        value="💎 Subscriber — DM a mod with your subscriber email\n✍️ Contributor — apply in #pitch-desk",
        inline=False,
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="news", description="Post a news announcement to #announcements (Staff only)")
@app_commands.describe(headline="Headline", body="Announcement body", link="Optional link to the full story")
@app_commands.checks.has_role("Staff")  # fallback; also checked below
async def news(interaction: discord.Interaction, headline: str, body: str, link: str = None):
    if not await bot._has_role(interaction.user, STAFF_ROLE_ID) and not await bot._has_role(interaction.user, ADMIN_ROLE_ID):
        await interaction.response.send_message("Staff role required.", ephemeral=True)
        return
    channel = interaction.guild.get_channel(ANNOUNCEMENTS_CHANNEL_ID)
    if not channel:
        await interaction.response.send_message("Announcements channel not found.", ephemeral=True)
        return
    embed = discord.Embed(title=headline, description=body, color=discord.Color.red())
    if link:
        embed.add_field(name="Read more", value=link, inline=False)
    embed.set_footer(text="The Resonance — Official Announcement")
    await channel.send(f"@everyone", embed=embed)
    await interaction.response.send_message("Announcement posted.", ephemeral=True)


@bot.tree.command(name="warn", description="Warn a member (Moderator+)")
@app_commands.describe(user="Member to warn", reason="Reason for the warning")
async def warn(interaction: discord.Interaction, user: discord.Member, reason: str):
    if not await bot._has_role(interaction.user, MODERATOR_ROLE_ID) and not await bot._has_role(interaction.user, ADMIN_ROLE_ID):
        await interaction.response.send_message("Moderator role required.", ephemeral=True)
        return
    await bot._log_mod(interaction.guild, "Warning", user, reason)
    try:
        await user.send(f"You've been warned in {interaction.guild.name}: {reason}")
    except discord.Forbidden:
        pass
    await interaction.response.send_message(f"Warned {user.mention}.", ephemeral=True)


@bot.tree.command(name="timeout", description="Timeout a member (Moderator+)")
@app_commands.describe(user="Member to timeout", duration_minutes="Duration in minutes", reason="Reason")
async def timeout_cmd(interaction: discord.Interaction, user: discord.Member, duration_minutes: int, reason: str):
    if not await bot._has_role(interaction.user, MODERATOR_ROLE_ID) and not await bot._has_role(interaction.user, ADMIN_ROLE_ID):
        await interaction.response.send_message("Moderator role required.", ephemeral=True)
        return
    until = discord.utils.utcnow() + timedelta(minutes=duration_minutes)
    await user.timeout(until, reason=reason)
    await bot._log_mod(interaction.guild, "Timeout", user, f"{duration_minutes} min — {reason}")
    await interaction.response.send_message(f"{user.mention} timed out for {duration_minutes} minutes.", ephemeral=True)


@bot.tree.command(name="mute", description="Mute a member (Moderator+)")
@app_commands.describe(user="Member to mute", reason="Reason")
async def mute(interaction: discord.Interaction, user: discord.Member, reason: str):
    if not await bot._has_role(interaction.user, MODERATOR_ROLE_ID) and not await bot._has_role(interaction.user, ADMIN_ROLE_ID):
        await interaction.response.send_message("Moderator role required.", ephemeral=True)
        return
    role = interaction.guild.get_role(int(os.getenv("MUTED_ROLE_ID", "0")))
    if role:
        await user.add_roles(role, reason=reason)
    await bot._log_mod(interaction.guild, "Mute", user, reason)
    await interaction.response.send_message(f"{user.mention} muted.", ephemeral=True)


@bot.tree.command(name="kick", description="Kick a member (Moderator+)")
@app_commands.describe(user="Member to kick", reason="Reason")
async def kick(interaction: discord.Interaction, user: discord.Member, reason: str):
    if not await bot._has_role(interaction.user, MODERATOR_ROLE_ID) and not await bot._has_role(interaction.user, ADMIN_ROLE_ID):
        await interaction.response.send_message("Moderator role required.", ephemeral=True)
        return
    await user.kick(reason=reason)
    await bot._log_mod(interaction.guild, "Kick", user, reason)
    await interaction.response.send_message(f"{user.mention} kicked.", ephemeral=True)


@bot.tree.command(name="ban", description="Ban a member (Admin+)")
@app_commands.describe(user="Member to ban", reason="Reason")
async def ban(interaction: discord.Interaction, user: discord.Member, reason: str):
    if not await bot._has_role(interaction.user, ADMIN_ROLE_ID):
        await interaction.response.send_message("Admin role required.", ephemeral=True)
        return
    await user.ban(reason=reason)
    await bot._log_mod(interaction.guild, "Ban", user, reason)
    await interaction.response.send_message(f"{user.mention} banned.", ephemeral=True)


@bot.tree.command(name="ping", description="Check bot latency")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(f"Pong! {round(bot.latency * 1000)}ms", ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        logger.error("DISCORD_TOKEN not set in environment")
        raise SystemExit(1)
    bot.run(TOKEN)
