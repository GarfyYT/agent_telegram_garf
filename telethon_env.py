import asyncio
import textwrap
import random
import json
import os
import io
from datetime import timedelta
from telethon import TelegramClient
from telethon import functions, types
from telethon.tl.functions.account import UpdateProfileRequest
from telethon.tl.functions.channels import CreateChannelRequest
from telethon.tl.types import UserStatusOnline, UserStatusOffline, UserStatusRecently, UserStatusLastWeek, UserStatusLastMonth
from telethon.tl.types import MessageMediaPhoto, MessageMediaDocument, DocumentAttributeSticker, DocumentAttributeImageSize
from config import API_ID, API_HASH, SESSION_NAME

class TelegramEnvironment:
    def __init__(self):
        self.client = TelegramClient(SESSION_NAME, API_ID, API_HASH)
        self.current_chat = None
        self.current_peer_id = None
        self.history_offset = 0
        self.current_max_msg_id = 0
        
        # Кэш медиа для просмотра
        self.media_cache = {}  # msg_id -> (file_bytes, filename)
        self.last_analyzed_image = None  # последнее проанализированное изображение
        
        self.memory_file = "memory.json"
        self.state_file = "state.json"
        self.temp_dir = "temp_media"
        self._load_data()
        self._ensure_temp_dir()

    def _ensure_temp_dir(self):
        """Создаём временную директорию для медиа"""
        if not os.path.exists(self.temp_dir):
            os.makedirs(self.temp_dir)

    def _load_data(self):
        self.memory = {}
        self.state = {}
        if os.path.exists(self.memory_file):
            with open(self.memory_file, 'r', encoding='utf-8') as f:
                try: self.memory = json.load(f)
                except: pass
        if os.path.exists(self.state_file):
            with open(self.state_file, 'r', encoding='utf-8') as f:
                try: self.state = json.load(f)
                except: pass

    def _save_data(self):
        with open(self.memory_file, 'w', encoding='utf-8') as f:
            json.dump(self.memory, f, ensure_ascii=False, indent=2)
        with open(self.state_file, 'w', encoding='utf-8') as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)

    def _mark_chat_as_processed(self):
        if self.current_peer_id and self.current_max_msg_id > 0:
            peer_str = str(self.current_peer_id)
            if self.current_max_msg_id > self.state.get(peer_str, 0):
                self.state[peer_str] = self.current_max_msg_id
                self._save_data()

    async def start(self):
        await self.client.start()
        print("✅ Telethon клиент запущен! Доступны расширенные возможности.")

    def _get_status_string(self, entity) -> str:
        if getattr(entity, 'bot', False):
            return "[🤖 БОТ]"
        if not hasattr(entity, 'status') or not entity.status:
            return ""
        status = entity.status
        if isinstance(status, UserStatusOnline): return "[🟢 В сети]"
        elif isinstance(status, UserStatusOffline):
            if status.was_online:
                msk_time = status.was_online + timedelta(hours=3)
                return f"[⚪️ Был(а) {msk_time.strftime('%d.%m %H:%M')}]"
            return "[⚪️ Не в сети]"
        elif isinstance(status, UserStatusRecently): return "[🟡 Был(а) недавно]"
        return ""

    async def _force_read(self, entity):
        """Железобетонный сброс счетчика непрочитанных сообщений"""
        try:
            # Получаем самое последнее сообщение в чате
            last_msgs = await self.client.get_messages(entity, limit=1)
            if last_msgs:
                # Говорим Телеграму: "Я прочитал всё вплоть до этого сообщения"
                await self.client.send_read_acknowledge(entity, max_id=last_msgs[0].id, clear_mentions=True)
        except Exception as e:
            print(f"⚠️ Не смог пометить чат прочитанным: {e}")

    def _describe_media(self, message) -> str:
        """Возвращает описание медиа в сообщении"""
        if not message.media:
            return None
        
        media_info = {"type": None, "details": None, "msg_id": message.id}
        
        if isinstance(message.media, MessageMediaPhoto):
            media_info["type"] = "photo"
            media_info["details"] = "📷 Фото"
            return media_info
        
        elif isinstance(message.media, MessageMediaDocument):
            doc = message.media.document
            mime_type = getattr(doc, 'mime_type', '')
            
            # Проверяем на стикер
            for attr in doc.attributes:
                if isinstance(attr, DocumentAttributeSticker):
                    media_info["type"] = "sticker"
                    media_info["details"] = f"🎭 Стикер: {attr.alt}" if attr.alt else "🎭 Стикер"
                    return media_info
            
            # GIF/видео
            if 'gif' in mime_type or 'video' in mime_type:
                media_info["type"] = "gif" if 'gif' in mime_type else "video"
                media_info["details"] = "🎬 GIF" if 'gif' in mime_type else "🎬 Видео"
                return media_info
            
            # Другие документы
            if 'image' in mime_type:
                media_info["type"] = "image"
                media_info["details"] = "🖼️ Изображение"
                return media_info
            
            media_info["type"] = "document"
            media_info["details"] = f"📄 Файл ({mime_type})"
            return media_info
        
        return None

    async def _download_media_from_message(self, message) -> tuple:
        """Скачивает медиа из сообщения в байты, возвращает (bytes, filename)"""
        if not message.media:
            return None, None
        
        try:
            # Скачиваем в буфер памяти
            buffer = io.BytesIO()
            await self.client.download_media(message, file=buffer)
            file_bytes = buffer.getvalue()
            
            # Определяем имя файла и расширение
            filename = f"media_{message.id}"
            
            if isinstance(message.media, MessageMediaPhoto):
                filename += ".jpg"
            elif isinstance(message.media, MessageMediaDocument):
                doc = message.media.document
                mime = getattr(doc, 'mime_type', '')
                if 'gif' in mime:
                    filename += ".gif"
                elif 'video' in mime:
                    filename += ".mp4"
                elif 'png' in mime:
                    filename += ".png"
                elif 'jpeg' in mime or 'jpg' in mime:
                    filename += ".jpg"
                elif 'webp' in mime:
                    filename += ".webp"
                else:
                    # Проверяем стикер
                    for attr in doc.attributes:
                        if isinstance(attr, DocumentAttributeSticker):
                            filename += ".webp"
                            break
                    else:
                        filename += ".bin"
            
            return file_bytes, filename
            
        except Exception as e:
            print(f"❌ Ошибка скачивания медиа: {e}")
            return None, None

    async def download_avatar(self, entity) -> tuple:
        """Скачивает аватар пользователя/чата, возвращает (bytes, filename)"""
        try:
            # Получаем фото профиля
            photos = await self.client.get_profile_photos(entity, limit=1)
            if not photos:
                return None, None
            
            buffer = io.BytesIO()
            await self.client.download_media(photos[0], file=buffer)
            file_bytes = buffer.getvalue()
            
            filename = f"avatar_{getattr(entity, 'id', 'unknown')}.jpg"
            return file_bytes, filename
            
        except Exception as e:
            print(f"❌ Ошибка скачивания аватара: {e}")
            return None, None

    async def get_screen_state(self) -> str:
        if self.current_chat is None:
            # === ГЛАВНОЕ МЕНЮ ===
            try:
                dialogs = await self.client.get_dialogs(limit=15)
                screen = "📱 ТЕКУЩИЙ ЭКРАН: Главное меню (Список чатов)\n\n"
                for d in dialogs:
                    entity = d.entity
                    if hasattr(entity, 'left') and entity.left: continue
                    if hasattr(entity, 'kicked') and entity.kicked: continue
                    if hasattr(entity, 'deactivated') and entity.deactivated: continue

                    unread = f"[НОВЫХ: {d.unread_count}]" if d.unread_count > 0 else ""
                    chat_name = d.name
                    username = getattr(d.entity, 'username', 'нет')
                    
                    # Описание медиа в превью
                    msg_preview = "..."
                    if d.message:
                        if d.message.media:
                            media_desc = self._describe_media(d.message)
                            if media_desc:
                                text = media_desc["details"]
                            else:
                                text = "[Медиа]"
                        else:
                            text = d.message.text.replace('\n', ' ') if d.message.text else '[Пусто]'
                        prefix = "Ты: " if d.message.out else f"{chat_name}: "
                        msg_preview = f"{prefix}{text[:50]}"

                    screen += f"- {chat_name} (ID: {d.entity.id} | @{username}) {unread}\n"
                    screen += f"  👉 {msg_preview}...\n"
                return screen
            except Exception as e:
                return f"Ошибка меню: {e}"
        else:
            # === ВНУТРИ ЧАТА / КАНАЛА ===
            try:
                entity = await self.client.get_entity(self.current_chat)
                self.current_peer_id = entity.id
                await self._force_read(entity)

                # Безопасное получение названия (для юзеров first_name, для каналов title)
                if hasattr(entity, 'title'):
                    chat_title = entity.title
                elif hasattr(entity, 'first_name'):
                    chat_title = entity.first_name
                else:
                    chat_title = "Неизвестно"
                
                status_str = self._get_status_string(entity)
                messages = await self.client.get_messages(entity, limit=15, add_offset=self.history_offset)
                
                screen = f"📱 ОТКРЫТ ЧАТ/КАНАЛ: {chat_title} (ID: {entity.id}) {status_str}\n\n"
                
                for m in reversed(messages):
                    if m.id > self.current_max_msg_id: self.current_max_msg_id = m.id
                    
                    # Получаем имя отправителя
                    sender = await m.get_sender()
                    if m.out:
                        sender_name = "Ты"
                    elif sender:
                        sender_name = getattr(sender, 'first_name', getattr(sender, 'title', 'Участник'))
                    else:
                        sender_name = "Участник"

                    # Логика реплая
                    reply_info = ""
                    if m.reply_to:
                        try:
                            # Пытаемся получить текст сообщения, на которое ответили
                            replied_msg = await self.client.get_messages(entity, ids=m.reply_to.reply_to_msg_id)
                            if replied_msg and replied_msg.text:
                                snippet = replied_msg.text[:20].replace('\n', ' ')
                                reply_info = f" (Ответ на: {snippet}...)"
                        except: pass

                    txt = m.text if m.text else "[Медиа]"
                    screen += f"[{m.date.strftime('%H:%M')}] {sender_name} (ID: {m.id}){reply_info}: {txt}\n"
                
                return screen
            except Exception as e:
                self.current_chat = None
                return f"Ошибка чата: {e}"

    async def execute_action(self, action: dict) -> str:
        act = action.get("action")
        
        try:
            if act == "execute_telethon":
                code = action.get("code")
                if not code: return "⚠️ Пустой код!"
                wrapped_code = f"async def _exec_temp(client):\n{textwrap.indent(code, '    ')}"
                loc = {}
                exec(wrapped_code, globals(), loc)
                await loc['_exec_temp'](self.client)
                return f"🖥️ Скрипт Telethon успешно выполнен."

            elif act == "open_chat":
                peer = action.get("peer")
                if isinstance(peer, str) and (peer.isdigit() or (peer.startswith('-') and peer[1:].isdigit())):
                    peer = int(peer)
                
                try:
                    entity = await self.client.get_entity(peer)
                except ValueError:
                    return f"❌ Не могу найти {peer}. Нужно сначала найти его глобальным поиском или он не существует."

                self.current_chat = entity
                self.current_peer_id = entity.id
                self.history_offset = 0
                
                # ПРИНУДИТЕЛЬНО ЧИТАЕМ ПРИ ОТКРЫТИИ ЧАТА
                await self._force_read(entity)
                    
                title = getattr(entity, 'title', getattr(entity, 'first_name', str(peer)))
                return f"✅ Открыт: {title}"

            elif act == "scroll_up":
                if not self.current_chat: return "Ошибка: открой чат!"
                self.history_offset += 15
                return f"Прокрутил историю вверх. (Смещение: {self.history_offset})"

            elif act == "close_chat":
                self.current_chat = None
                self.current_peer_id = None
                self.history_offset = 0
                self.media_cache = {}
                return "Вы вернулись в меню."

            elif act == "type_message":
                """Отправка одного сообщения"""
                if not self.current_chat: return "Ошибка: ты в меню!"
                text = action.get("text")
                reply_to = action.get("reply_to")
                if not text: return "⚠️ Пустое сообщение!"

                await self._force_read(self.current_chat)
                typing_delay = max(1.5, len(str(text)) / random.uniform(5.0, 8.0))
                
                async with self.client.action(self.current_chat, 'typing'):
                    await asyncio.sleep(typing_delay)

                await self.client.send_message(self.current_chat, str(text), reply_to=reply_to)
                self._mark_chat_as_processed()
                return f"Отправлено: {text}"

            elif act == "type_messages":
                """Отправка списка сообщений"""
                if not self.current_chat: return "Ошибка: ты в меню!"
                
                msgs = action.get("messages", [])
                reply_to = action.get("reply_to")
                
                if isinstance(msgs, str):
                    msgs = [m.strip() for m in msgs.split("||") if m.strip()]
                
                if not msgs: return "⚠️ Пустой список!"
                
                await self._force_read(self.current_chat)
                
                for i, txt in enumerate(msgs):
                    if i > 0: await asyncio.sleep(random.uniform(1.0, 2.0))
                    
                    typing_delay = max(1.5, len(str(txt)) / random.uniform(5.0, 8.0))
                    async with self.client.action(self.current_chat, 'typing'):
                        await asyncio.sleep(typing_delay)
                    
                    # Реплай только на самое первое сообщение в пачке
                    await self.client.send_message(self.current_chat, str(txt), reply_to=reply_to if i == 0 else None)
                
                self._mark_chat_as_processed()
                return f"Отправлено {len(msgs)} сообщений"

            elif act == "send_reaction":
                if not self.current_chat: return "Ошибка: ты в меню!"
                emoji = action.get("emoji", "👍")
                msg_id = action.get("msg_id")
                
                # Если msg_id не передан, берем самое последнее сообщение
                if msg_id:
                    messages = [await self.client.get_messages(self.current_chat, ids=int(msg_id))]
                else:
                    messages = await self.client.get_messages(self.current_chat, limit=1)
                
                if messages and messages[0]:
                    target_msg = messages[0]
                    # Используем официальный запрос для установки реакции
                    from telethon.tl.types import ReactionEmoji
                    await self.client(functions.messages.SendReactionRequest(
                        peer=self.current_chat,
                        msg_id=target_msg.id,
                        reaction=[ReactionEmoji(emoticon=emoji)]
                    ))
                    return f"Поставил реакцию {emoji} на сообщение {target_msg.id}"
                return "Нет сообщений для реакции."

            elif act == "check_profile":
                peer = action.get("peer") or self.current_chat
                if not peer: return "Укажи peer или открой чат."

                entity = await self.client.get_entity(peer)
                full = await self.client(functions.users.GetFullUserRequest(entity))

                # ===== ОСНОВНАЯ ИНФОРМАЦИЯ =====
                first_name = getattr(entity, 'first_name', '')
                last_name = getattr(entity, 'last_name', '') or ''
                full_name = f"{first_name} {last_name}".strip()
                username = getattr(entity, 'username', None)
                user_id = entity.id
                phone = getattr(entity, 'phone', None)
                is_bot = getattr(entity, 'bot', False)
                is_verified = getattr(entity, 'verified', False)
                is_premium = getattr(entity, 'premium', False)
                is_scam = getattr(entity, 'scam', False)
                is_fake = getattr(entity, 'fake', False)

                # ===== СТАТУС ОНЛАЙН =====
                status_str = self._get_status_string(entity)

                # ===== БИО (описание профиля) =====
                bio = full.full_user.about if hasattr(full.full_user, 'about') else None
                bio = bio or "Нет описания"

                # ===== ДЕНЬ РОЖДЕНИЯ =====
                birthday = None
                if hasattr(full.full_user, 'birthday') and full.full_user.birthday:
                    b = full.full_user.birthday
                    day = getattr(b, 'day', '?')
                    month = getattr(b, 'month', '?')
                    year = getattr(b, 'year', None)
                    if year:
                        birthday = f"{day}.{month}.{year}"
                    else:
                        birthday = f"{day}.{month}"

                # ===== ЛИЧНЫЙ КАНАЛ =====
                personal_channel = None
                if hasattr(full.full_user, 'personal_channel_id') and full.full_user.personal_channel_id:
                    # Ищем канал в списке чатов из ответа
                    for chat in full.chats:
                        if getattr(chat, 'id', None) == full.full_user.personal_channel_id:
                            ch_title = getattr(chat, 'title', 'Без названия')
                            ch_username = getattr(chat, 'username', None)
                            ch_participants = getattr(chat, 'participants_count', '?')
                            personal_channel = {
                                'title': ch_title,
                                'username': ch_username,
                                'participants': ch_participants
                            }
                            break
                    if not personal_channel:
                        personal_channel = {'title': f'Канал ID: {full.full_user.personal_channel_id}', 'username': None, 'participants': '?'}

                # ===== ОБЩИЕ ЧАТЫ =====
                common_chats = getattr(full.full_user, 'common_chats_count', 0)

                # ===== ЗВОНКИ =====
                phone_calls = getattr(full.full_user, 'phone_calls_available', False)
                video_calls = getattr(full.full_user, 'video_calls_available', False)

                # ===== ЗВЁЗДЫ =====
                stars_info = None
                if hasattr(full.full_user, 'stars_rating') and full.full_user.stars_rating:
                    sr = full.full_user.stars_rating
                    stars_info = {
                        'level': getattr(sr, 'level', 0),
                        'stars': getattr(sr, 'stars', 0)
                    }

                # ===== ПОДАРКИ =====
                gifts_count = getattr(full.full_user, 'stargifts_count', 0)

                # ===== ФОРМИРОВАНИЕ ВЫВОДА =====
                result = f"═══════════════════════════════\n"
                result += f"📱 ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ\n"
                result += f"═══════════════════════════════\n\n"

                # Имя и статус
                result += f"👤 Имя: {full_name}\n"

                # Бейджи
                badges = []
                if is_verified: badges.append("✅ Верифицирован")
                if is_premium: badges.append("⭐ Premium")
                if is_bot: badges.append("🤖 Бот")
                if is_scam: badges.append("⚠️ SCAM")
                if is_fake: badges.append("🚫 FAKE")
                if badges:
                    result += f"🏷 Статус: {' | '.join(badges)}\n"

                result += f"\n"

                # Юзернейм
                if username:
                    result += f"📛 Юзернейм: @{username}\n"
                else:
                    result += f"📛 Юзернейм: (не установлен)\n"

                # ID
                result += f"🆔 ID: {user_id}\n"

                # Телефон
                if phone:
                    result += f"📞 Телефон: +{phone}\n"

                # Онлайн статус
                result += f"\n💡 Статус: {status_str if status_str else 'Неизвестно'}\n"

                # Био
                result += f"\n📝 О себе:\n{bio}\n"

                # День рождения
                if birthday:
                    result += f"\n🎂 День рождения: {birthday}\n"

                # Личный канал
                result += f"\n"
                if personal_channel:
                    result += f"📺 Личный канал:\n"
                    result += f"   • Название: {personal_channel['title']}\n"
                    if personal_channel['username']:
                        result += f"   • Ссылка: @{personal_channel['username']}\n"
                    result += f"   • Подписчиков: {personal_channel['participants']}\n"
                else:
                    result += f"📺 Личный канал: Не прикреплён\n"

                # Общие чаты
                if common_chats > 0:
                    result += f"\n👥 Общих чатов: {common_chats}\n"

                # Звонки
                calls_info = []
                if phone_calls: calls_info.append("📞 Звонки")
                if video_calls: calls_info.append("📹 Видеозвонки")
                if calls_info:
                    result += f"\n📱 Доступно: {' | '.join(calls_info)}\n"

                # Звёзды и подарки
                if stars_info and stars_info['stars'] > 0:
                    result += f"\n⭐ Рейтинг звёзд: Уровень {stars_info['level']} ({stars_info['stars']} ⭐)\n"
                if gifts_count > 0:
                    result += f"🎁 Получено подарков: {gifts_count}\n"

                result += f"\n═══════════════════════════════"

                return result

            elif act == "view_image":
                """Просмотр изображения (фото, стикер, аватар)"""
                image_type = action.get("image_type", "media")  # media или avatar
                msg_id = action.get("msg_id")
                peer = action.get("peer")
                custom_prompt = action.get("prompt", "Опиши что ты видишь на этом изображении подробно.")
                
                file_bytes = None
                filename = None
                
                if image_type == "avatar":
                    # Скачиваем аватар
                    if peer:
                        entity = await self.client.get_entity(peer)
                    elif self.current_chat:
                        entity = self.current_chat
                    else:
                        return "❌ Укажи peer или открой чат для просмотра аватара."
                    
                    file_bytes, filename = await self.download_avatar(entity)
                    if not file_bytes:
                        return "❌ Не удалось скачать аватар (возможно, его нет)."
                    
                else:  # media
                    if not self.current_chat:
                        return "❌ Открой чат сначала!"
                    
                    if msg_id:
                        # Получаем конкретное сообщение по ID
                        try:
                            msg_id_int = int(msg_id)
                            messages = await self.client.get_messages(self.current_chat, ids=msg_id_int)
                            if messages and messages.media:
                                file_bytes, filename = await self._download_media_from_message(messages)
                            else:
                                return f"❌ Сообщение {msg_id} не найдено или не содержит медиа."
                        except Exception as e:
                            return f"❌ Ошибка получения сообщения: {e}"
                    else:
                        # Ищем последнее сообщение с медиа
                        async for msg in self.client.iter_messages(self.current_chat, limit=20):
                            if msg.media:
                                file_bytes, filename = await self._download_media_from_message(msg)
                                if file_bytes:
                                    break
                        
                        if not file_bytes:
                            return "❌ Не найдено медиа в последних 20 сообщениях."
                
                if not file_bytes:
                    return "❌ Не удалось получить изображение."
                
                # Сохраняем для последующего анализа
                self.last_analyzed_image = {
                    "bytes": file_bytes,
                    "filename": filename,
                    "prompt": custom_prompt
                }
                
                # Сохраняем во временный файл
                temp_path = os.path.join(self.temp_dir, filename)
                with open(temp_path, "wb") as f:
                    f.write(file_bytes)
                
                return f"✅ ИЗОБРАЖЕНИЕ ГОТОВО К АНАЛИЗУ\n📁 Файл: {filename}\n📊 Размер: {len(file_bytes)} байт\n💡 Промпт для AI: {custom_prompt}\n\nИспользуй 'analyze_image' чтобы отправить на анализ в AI."

            elif act == "analyze_image":
                """Возвращает данные для анализа изображения AI"""
                if not self.last_analyzed_image:
                    return "❌ Сначала используй view_image чтобы загрузить изображение!"
                
                # Возвращаем данные для внешней обработки
                return {
                    "action": "analyze_image",
                    "file_bytes": self.last_analyzed_image["bytes"],
                    "filename": self.last_analyzed_image["filename"],
                    "prompt": self.last_analyzed_image["prompt"]
                }

            elif act == "create_channel":
                title = action.get("title", "Мой щитпост")
                about = action.get("about", "")
                created = await self.client(CreateChannelRequest(title=title, about=about, megagroup=False))
                channel_id = created.chats[0].id
                return f"✅ Канал '{title}' создан! ID: {channel_id}. Можешь писать туда через post_to_channel."

            elif act == "update_my_profile":
                first_name = action.get("first_name", "")
                about = action.get("bio", "")
                await self.client(UpdateProfileRequest(first_name=first_name, about=about))
                return f"✅ Свой профиль обновлен! Имя: {first_name}, Описание: {about}"

            elif act == "post_to_channel":
                channel_id = action.get("channel_id")
                text = action.get("text")
                if not channel_id or not text: return "Нужен channel_id и text."
                await self.client.send_message(channel_id, text)
                return f"📢 Опубликовано: {text[:20]}..."
            
            elif act == "wait":
                delay = min(int(action.get("delay", 10)), 120)
                return f"💤 Жду {delay} секунд..."
            
            return "Неизвестная команда."

        except Exception as e:
            return f"⚠️ ОШИБКА ДЕЙСТВИЯ: {str(e)}."