import discord
from discord.ext import commands
from discord import app_commands
import os
import re
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True

bot = commands.Bot(command_prefix=".", intents=intents, help_command=None)

# Storage (use a DB like SQLite for production)
autoroles = {}          # {guild_id: [role_ids]}
welcome_settings = {}   # {guild_id: {...}}


# ---------- HELPERS ----------
def parse_color(value: str) -> discord.Color:
    value = value.strip().lower()
    if value.startswith("#"):
        value = value[1:]
    try:
        return discord.Color(int(value, 16))
    except ValueError:
        raise commands.BadArgument("Invalid color hex.")


async def send_log_or_fallback(ctx, content=None, embed=None):
    try:
        await ctx.send(content=content, embed=embed, delete_after=10)
    except Exception:
        pass


# ---------- 1. .embed ----------
@bot.command(name="embed")
@commands.has_permissions(manage_messages=True)
async def embed_cmd(ctx, title: str, description: str, color: str, thumbnail: str = "none", pin: str = "no"):
    """Usage: .embed <title> <description> <color> <thumbnail|none> <yes/no>"""
    try:
        color_obj = parse_color(color)
    except commands.BadArgument as e:
        return await ctx.send(f"❌ {e}")

    embed = discord.Embed(title=title, description=description, color=color_obj)
    if thumbnail.lower() != "none" and thumbnail.startswith("http"):
        embed.set_thumbnail(url=thumbnail)
    embed.set_footer(text=f"Posted by {ctx.author}")

    ping = "@everyone" if pin.lower() in ("yes", "y", "true") else None
    msg = await ctx.send(content=ping, embed=embed, allowed_mentions=discord.AllowedMentions(everyone=True))

    if pin.lower() in ("yes", "y", "true"):
        try:
            await msg.pin()
        except discord.Forbidden:
            pass

    await ctx.message.delete()


# ---------- 2. .dm ----------
@bot.command(name="dm")
@commands.has_permissions(administrator=True)
async def dm_cmd(ctx, user: discord.User, title: str, *, description: str):
    """Usage: .dm <user> <title> <description>"""
    embed = discord.Embed(title=title, description=description, color=discord.Color.blurple())
    embed.set_footer(text=f"From {ctx.guild.name}")

    try:
        await user.send(embed=embed)
        await ctx.send(f"✅ DM sent to {user.mention}", delete_after=8)
    except discord.Forbidden:
        await ctx.send(f"❌ Could not DM {user.mention} (DMs closed).", delete_after=8)


# ---------- 3. .dm-all ----------
@bot.command(name="dm-all")
@commands.has_permissions(administrator=True)
async def dm_all_cmd(ctx, title: str, *, description: str):
    """Usage: .dm-all <title> <description>"""
    embed = discord.Embed(title=title, description=description, color=discord.Color.gold())
    embed.set_footer(text=f"From {ctx.guild.name}")

    sent, failed = 0, 0
    status = await ctx.send("📨 Sending DMs...")

    for member in ctx.guild.members:
        if member.bot:
            continue
        try:
            await member.send(embed=embed)
            sent += 1
        except discord.Forbidden:
            failed += 1
        except Exception:
            failed += 1

    await status.edit(content=f"✅ Done. Sent: **{sent}** | Failed: **{failed}**")


# ---------- 4. .autorole ----------
@bot.command(name="autorole")
@commands.has_permissions(manage_roles=True)
async def autorole_cmd(ctx, action: str, role: discord.Role):
    """Usage: .autorole <add/remove> <role>"""
    if role >= ctx.guild.me.top_role:
        return await ctx.send("❌ I can't manage that role (it's higher than my top role).")

    if role.is_default():
        return await ctx.send("❌ Cannot use @everyone as autorole.")

    guild_roles = autoroles.setdefault(ctx.guild.id, [])

    if action.lower() == "add":
        if role.id in guild_roles:
            return await ctx.send(f"⚠️ {role.mention} is already an autorole.")
        guild_roles.append(role.id)
        await ctx.send(f"✅ Added {role.mention} to autoroles.")
    elif action.lower() == "remove":
        if role.id not in guild_roles:
            return await ctx.send(f"⚠️ {role.mention} is not an autorole.")
        guild_roles.remove(role.id)
        await ctx.send(f"✅ Removed {role.mention} from autoroles.")
    else:
        await ctx.send("❌ Usage: `.autorole <add/remove> <role>`")


@bot.event
async def on_member_join(member: discord.Member):
    guild = member.guild

    # Autoroles
    for role_id in autoroles.get(guild.id, []):
        role = guild.get_role(role_id)
        if role:
            try:
                await member.add_roles(role, reason="Autorole")
            except Exception:
                pass

    # Welcome message
    settings = welcome_settings.get(guild.id)
    if settings:
        channel = guild.get_channel(settings["channel_id"])
        if channel:
            embed = discord.Embed(
                title=settings["title"],
                description=settings["description"],
                color=discord.Color(int(settings["color"], 16))
            )
            if settings.get("thumbnail"):
                embed.set_thumbnail(url=settings["thumbnail"])
            embed.set_footer(text=f"Welcome to {guild.name}!")
            try:
                await channel.send(content=member.mention, embed=embed)
            except Exception:
                pass


# ---------- 5. setwelcome ----------
@bot.command(name="setwelcome")
@commands.has_permissions(administrator=True)
async def setwelcome_cmd(ctx, channel: discord.TextChannel, title: str, description: str, color: str, thumbnail: str = "none"):
    """Usage: .setwelcome <channel> <title> <description> <color> <thumbnail|none>"""
    try:
        color_obj = parse_color(color)
        color_hex = str(color_obj.value)
    except commands.BadArgument as e:
        return await ctx.send(f"❌ {e}")

    welcome_settings[ctx.guild.id] = {
        "channel_id": channel.id,
        "title": title,
        "description": description,
        "color": color_hex,
        "thumbnail": None if thumbnail.lower() == "none" else thumbnail
    }

    await ctx.send(f"✅ Welcome message set in {channel.mention}.")


# ---------- HELP ----------
@bot.command(name="help")
async def help_cmd(ctx):
    embed = discord.Embed(
        title="🤖 Blaze Node Bot Commands",
        color=discord.Color.orange(),
        description="Prefix: `.`"
    )
    embed.add_field(name="`.embed`", value="`.embed <title> <description> <color> <thumbnail|none> <yes/no>`", inline=False)
    embed.add_field(name="`.dm`", value="`.dm <user> <title> <description>`", inline=False)
    embed.add_field(name="`.dm-all`", value="`.dm-all <title> <description>`", inline=False)
    embed.add_field(name="`.autorole`", value="`.autorole <add/remove> <role>`", inline=False)
    embed.add_field(name="`.setwelcome`", value="`.setwelcome <channel> <title> <description> <color> <thumbnail|none>`", inline=False)
    await ctx.send(embed=embed)


# ---------- RUN ----------
@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user} (ID: {bot.user.id})")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} commands")
    except Exception as e:
        print(f"Sync error: {e}")


if __name__ == "__main__":
    bot.run(TOKEN)
