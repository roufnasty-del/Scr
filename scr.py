import asyncio
import base64
import re
import logging
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError, ChannelPrivateError

# ================= CONFIGURATION =================
API_ID = 33982887  # Replace with your actual API ID when obtained
API_HASH = "f2c191d8603cd17ff6c4f8b914c24885"  # Replace with your actual API hash
BOT_TOKEN = "8560540262:AAG_zP723hrB-SNuNQwpswASIqoQrnrAcwU"  # Get from @BotFather
SESSION_NAME = "scraper_session"  # Creates scraper_session.session file
# =================================================

# Enable detailed logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize client
client = TelegramClient(SESSION_NAME, API_ID, API_HASH)

def decode_cc(base64_str):
    """Decode Base64 string and validate CC format."""
    try:
        # Clean the string
        base64_str = base64_str.strip()
        
        # Add padding if needed
        missing_padding = len(base64_str) % 4
        if missing_padding:
            base64_str += '=' * (4 - missing_padding)
        
        # Decode
        decoded_bytes = base64.b64decode(base64_str, validate=True)
        decoded = decoded_bytes.decode('utf-8')
        
        # Validate format: CC|MM|YY|CVV
        parts = decoded.split('|')
        if len(parts) == 4:
            # Validate each part
            cc, month, year, cvv = parts
            if (len(cc) in [15, 16] and cc.isdigit() and
                len(month) == 2 and month.isdigit() and
                len(year) == 2 and year.isdigit() and
                len(cvv) == 3 and cvv.isdigit()):
                return f"{cc}|{month}|{year}|{cvv}"
    except Exception as e:
        logger.debug(f"Failed to decode {base64_str}: {e}")
    return None

async def scrape_entity(entity, amount, progress_callback=None):
    """Scrape messages from entity and extract CC data."""
    scraped = []
    count = 0
    
    try:
        async for message in client.iter_messages(entity, limit=amount * 3):  # Fetch extra to account for non-CC messages
            if len(scraped) >= amount:
                break
                
            if message.text:
                # Find all potential Base64 strings
                text = message.text.replace('\n', ' ').replace('\r', ' ')
                
                # Multiple regex patterns to catch variations
                patterns = [
                    r'([A-Za-z0-9+/]{20,}={0,2})',  # Standard Base64
                    r'➪\s*([A-Za-z0-9+/]+)',       # With arrow symbol
                    r'CC:\s*([A-Za-z0-9+/]+)',      # With CC prefix
                ]
                
                for pattern in patterns:
                    matches = re.findall(pattern, text)
                    for match in matches:
                        if len(match) > 10:  # Reasonable minimum length
                            decoded = decode_cc(match)
                            if decoded and decoded not in scraped:
                                scraped.append(decoded)
                                logger.info(f"Found: {decoded}")
                                
                                if progress_callback and len(scraped) % 10 == 0:
                                    await progress_callback(f"Found {len(scraped)}/{amount}")
                                
                                if len(scraped) >= amount:
                                    break
                    if len(scraped) >= amount:
                        break
            
            count += 1
            # Anti-flood delay
            if count % 50 == 0:
                await asyncio.sleep(1)
                
    except FloodWaitError as e:
        logger.warning(f"Flood wait: {e.seconds} seconds")
        await asyncio.sleep(e.seconds)
    except Exception as e:
        logger.error(f"Error during scrape: {e}")
    
    return scraped

@client.on(events.NewMessage(pattern='/start'))
async def start_handler(event):
    """Handle /start command."""
    await event.reply(
        "**CC Scraper Bot**\n\n"
        "Usage: `/scr @username 100`\n"
        "or: `/scr https://t.me/username 100`\n\n"
        "This will scrape the target for 100 CC entries."
    )

@client.on(events.NewMessage(pattern='/scr'))
async def scrape_handler(event):
    """Handle /scr command."""
    # Parse command
    try:
        args = event.message.text.split()
        if len(args) != 3:
            await event.reply("❌ **Usage:** `/scr @username_or_link amount`\nExample: `/scr @vip_scrapper1 100`")
            return
            
        target = args[1].strip()
        amount = int(args[2].strip())
        
        if amount > 1000:
            await event.reply("⚠️ **Warning:** Maximum amount is 1000 for performance reasons.")
            amount = 1000
        if amount < 1:
            await event.reply("❌ Amount must be at least 1.")
            return
            
    except ValueError:
        await event.reply("❌ **Invalid amount.** Please provide a number.")
        return
    except Exception as e:
        await event.reply(f"❌ **Error parsing command:** {e}")
        return
    
    # Start progress message
    progress_msg = await event.reply(f"🔄 **Starting scrape...**\nTarget: {target}\nAmount: {amount}")
    
    async def update_progress(text):
        """Update progress message."""
        try:
            await progress_msg.edit(f"{progress_msg.text}\n{text}")
        except:
            pass
    
    # Resolve target
    try:
        # Clean target
        if target.startswith('https://t.me/'):
            target = target.replace('https://t.me/', '')
        if target.startswith('@'):
            target = target[1:]
        
        await update_progress("🔍 Resolving entity...")
        
        # Try different methods to resolve
        try:
            entity = await client.get_entity(target)
        except:
            # Try with @ prefix
            entity = await client.get_entity(f'@{target}')
            
        entity_type = "channel" if hasattr(entity, 'broadcast') and entity.broadcast else "group"
        await update_progress(f"✅ Resolved as {entity_type}: {entity.title}")
        
    except ValueError:
        await progress_msg.edit("❌ **Target not found.** Make sure:\n1. The bot is in the group/channel\n2. You have the correct username/link")
        return
    except ChannelPrivateError:
        await progress_msg.edit("❌ **Cannot access private channel.** Add the bot as admin.")
        return
    except Exception as e:
        await progress_msg.edit(f"❌ **Error resolving target:** {str(e)}")
        return
    
    # Start scraping
    await update_progress("⚡ Scraping messages...")
    
    try:
        scraped_data = await scrape_entity(entity, amount, update_progress)
        
        if not scraped_data:
            await progress_msg.edit("❌ **No valid CC data found.**\nMake sure messages contain Base64 encoded CC data.")
            return
        
        # Save to file
        filename = f"scraped_{target}_{len(scraped_data)}.txt"
        with open(filename, 'w', encoding='utf-8') as f:
            for item in scraped_data:
                f.write(item + '\n')
        
        # Send file
        await update_progress(f"✅ **Done!** Found {len(scraped_data)} entries.")
        await asyncio.sleep(1)
        
        await client.send_file(
            event.chat_id,
            filename,
            caption=f"✅ **Scrape Complete**\n"
                   f"• Target: {target}\n"
                   f"• Entries: {len(scraped_data)}\n"
                   f"• Format: CC|MM|YY|CVV",
            force_document=True
        )
        
        # Clean up
        import os
        os.remove(filename)
        
    except FloodWaitError as e:
        wait_time = e.seconds
        await progress_msg.edit(f"⏳ **Flood wait:** {wait_time} seconds.\nBot will resume automatically.")
        await asyncio.sleep(wait_time)
        # Retry
        await scrape_handler(event)
    except Exception as e:
        await progress_msg.edit(f"❌ **Scraping error:** {str(e)}")

async def main():
    """Start the bot."""
    # First, test connection
    logger.info("Connecting to Telegram...")
    
    try:
        await client.start(bot_token=BOT_TOKEN)
        
        # Get bot info
        me = await client.get_me()
        logger.info(f"Bot started as @{me.username}")
        logger.info(f"Bot ID: {me.id}")
        
        # Check if bot is working
        await client.send_message('me', '🤖 **Bot started successfully!**')
        
        # Keep running
        await client.run_until_disconnected()
        
    except Exception as e:
        logger.error(f"Failed to start bot: {e}")
        if "API_ID" in str(e):
            print("\n" + "="*50)
            print("ERROR: Invalid API credentials.")
            print("1. Go to https://my.telegram.org")
            print("2. Create app (select 'Desktop')")
            print("3. Get API_ID and API_HASH")
            print("4. Update the config in the code")
            print("="*50)

# Run the bot
if __name__ == "__main__":
    print("Starting CC Scraper Bot...")
    print("Press Ctrl+C to stop")
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBot stopped by user")
    except Exception as e:
        print(f"Fatal error: {e}")