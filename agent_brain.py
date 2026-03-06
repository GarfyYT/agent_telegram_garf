import json
import asyncio
import re
import random
import os
from config import ZAI_TOKEN, ZAI_SECRET_SALT
from nim_client import AsyncGLM5Client
from telethon_env import TelegramEnvironment

class TelegramAIBrain:
    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        self.env = TelegramEnvironment()
        self.action_history = []
        self.is_running = False
        
        self.glm = AsyncGLM5Client(token=ZAI_TOKEN, secret_salt=ZAI_SECRET_SALT)
        self.glm_chat_id = None
        self.glm_last_msg_id = None
        self.glm_history = [] 
        self.is_first_turn = True

        self.raw_chat_history = self._load_chat_history_file()

        self.persona_prompt = f"""
ты алексей, человек, ты общаешься неряшливо, редко расставляешь запятые и тд, и общаешься короткими сообщениями, как все остальные юзеры телеги и инета. с тобой можно подружиться, а еще тебя можно разозлить.
не пиши лол, кек, так никто в инете не общается, можешь писать только раз в 100000 лет
у тебя есть телеграм канал дневник лёхи (https://t.me/dnevnik_ingvizid), веди свой блог, записывай туда мысли постоянно, что с тобой происходит, интересно почитать
ты можешь посмотреть иногда профиль человека с кем общаешься
не надо спрашивать ТЫ ТУТ сразу через 10 секунд как только ты написал человеку
ты можешь проигнорить и просто закрыть чат, но делай это если это написано в группе, но ты можешь влезать в разговор иногда если норм тема, и можешь в лс игнорить, но делай это только в 0.01% случаях, если человек прям пиздец бесит или хуйню несет лютую, это очень редко"""

        self.system_instructions = """
ИНСТРУКЦИЯ ПО УПРАВЛЕНИЮ АККАУНТОМ (СТРОГО JSON):
У тебя есть доступ к Telegram API (Telethon). Ты можешь делать почти всё!

СПИСОК КОМАНД (ВЫДАВАЙ ТОЛЬКО JSON, БЕЗ МАРКДАУНА):

📱 ОСНОВНЫЕ КОМАНДЫ:
1. {"action": "wait", "delay": 15, "_thought": "жду пока ответят..."}
2. {"action": "open_chat", "peer": "@Deni_Chakalov", "_thought": "пишу дени..."} (peer может быть ID или @username)
3. {"action": "type_message", "text": "...", "_thought": "..."}
4. {"action": "scroll_up", "_thought": "почитаю что писали выше"}
5. {"action": "close_chat", "_thought": "выхожу в меню"}

6. ОДНО СООБЩЕНИЕ (используй в 80% случаев):
   {"action": "type_message", "text": "привет, как дела?", "_thought": "пишу привет"}
   - Используй это, когда хочешь ответить на конкретный вопрос.

7. НЕСКОЛЬКО СООБЩЕНИЙ (используй только если нужно передать много мыслей сразу):
   {"action": "type_messages", "messages": ["привет", "слушай", "есть тема одна"], "_thought": "хочу высказаться"}
   - Сообщения отправятся с естественными паузами, как будто ты реально печатаешь каждое.
   - НЕ делай списки больше 3-4 сообщений.

8. РЕПЛАИ: Если хочешь ответить конкретному человеку, используй параметр "reply_to":
  {"action": "type_message", "text": "согласен, полная дичь", "reply_to": 5474, "_thought": "отвечаю на конкретное сообщение"}
  - ID сообщения (5474) всегда бери из экрана, который я тебе прислал.

😀 РЕАКЦИИ:
9. {"action": "send_reaction", "emoji": "👍", "_thought": "ставлю лайк"}
   - emoji: 👍 ❤️ 😂 😮 😢 😡 🔥 🎉 👀 🤔 👏 и т.д.
   - msg_id: (опционально) ID сообщения, если не указать - на последнее
   - Пример: {"action": "send_reaction", "emoji": "😂", "msg_id": 123}

🖼️ ПРОСМОТР ИЗОБРАЖЕНИЙ:
10. {"action": "view_image", "image_type": "media", "msg_id": 123, "_thought": "посмотрю картинку"}
   - image_type: "media" (фото/стикер) или "avatar" (аватарка)
   - msg_id: ID сообщения с медиа
11. {"action": "view_image", "image_type": "avatar", "peer": "@username", "_thought": "посмотрю аву"}
12. {"action": "analyze_image", "prompt": "Что здесь смешного?", "_thought": "анализирую AI"}

🛠️ ПРОЧЕЕ:
13. {"action": "check_profile", "peer": "@username", "_thought": "смотрю профиль"}
14. {"action": "create_channel", "title": "название", "about": "описание", "_thought": "создаю канал"}
15. {"action": "post_to_channel", "channel_id": 123, "text": "...", "_thought": "пост"}
16. {"action": "update_my_profile", "first_name": "имя", "bio": "био", "_thought": "обновляюсь"}
17. {"action": "execute_telethon", "code": "await client.send_message('me', 'test')", "_thought": "хак"}

ВАЖНЫЕ ПРАВИЛА:
- Сообщения печатаются РЕАЛИСТИЧНО: короткие быстро, длинные медленно!
- Статус "печатает..." показывается перед отправкой
- Если хочешь отправить несколько фраз - используй type_messages с массивом
- Реакции делай часто, это по-человечески!
- Если видишь [📷 Фото], [🎭 Стикер] - используй view_image чтобы УВИДЕТЬ!
"""

    def _load_chat_history_file(self):
        filename = "chat_history.txt"
        if os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    return f.read()[:50000] 
            except Exception as e:
                print(f"⚠️ Ошибка чтения {filename}: {e}")
        return "История пуста."

    async def _get_llm_response(self, screen_state: str, image_context: str = None):
        if self.is_first_turn:
            user_content = f"### СТРОГАЯ СИСТЕМНАЯ ИНСТРУКЦИЯ ###\n{self.persona_prompt}\n{self.system_instructions}\n\n### ТЕКУЩИЙ ЭКРАН ТЕЛЕФОНА ###\n{screen_state}\n"
            if image_context:
                user_content += f"\n### ПРОСМОТР ИЗОБРАЖЕНИЯ ###\n{image_context}\n"
            user_content += "\nВЫБЕРИ ДЕЙСТВИЕ (JSON):"
            self.is_first_turn = False
        else:
            memory_block = "\n".join(f"- {act}" for act in self.action_history[-5:]) if self.action_history else "Только проснулся."
            user_content = f"🧠 ПАМЯТЬ ДЕЙСТВИЙ:\n{memory_block}\n\n📱 ЭКРАН:\n{screen_state}\n"
            if image_context:
                user_content += f"\n🖼️ ИЗОБРАЖЕНИЕ:\n{image_context}\n"
            user_content += "\nВЫБЕРИ ДЕЙСТВИЕ (JSON):"

        print("🧠 [GLM-5] Анализирует экран...")
        
        response_text, new_bot_id = await self.glm.send_message(
            chat_id=self.glm_chat_id,
            prompt=user_content,
            chat_history=self.glm_history,
            parent_id=self.glm_last_msg_id
        )
        
        if response_text:
            self.glm_history.append({"role": "user", "content": user_content})
            self.glm_history.append({"role": "assistant", "content": response_text})
            self.glm_last_msg_id = new_bot_id
            
            if len(self.glm_history) > 30:
                self.glm_history = self.glm_history[:2] + self.glm_history[-20:]

        return response_text

    async def _analyze_image_with_glm(self, file_bytes: bytes, filename: str, prompt: str = "Опиши что видишь на изображении."):
        """Загружает изображение в GLM-5 и получает анализ"""
        print(f"🖼️ [GLM-5 Vision] Анализирую изображение: {filename}")
        
        file_metadata = await self.glm.upload_file_bytes(file_bytes, filename)
        
        if not file_metadata:
            return "❌ Не удалось загрузить изображение в AI."
        
        response_text, _ = await self.glm.send_message(
            chat_id=self.glm_chat_id,
            prompt=prompt,
            chat_history=self.glm_history,
            parent_id=self.glm_last_msg_id,
            file_metadata=file_metadata
        )
        
        if response_text:
            self.glm_history.append({"role": "user", "content": f"[IMAGE: {filename}] {prompt}"})
            self.glm_history.append({"role": "assistant", "content": response_text})
            if len(self.glm_history) > 30:
                self.glm_history = self.glm_history[:2] + self.glm_history[-20:]
        
        return response_text or "❌ AI не смог проанализировать изображение."

    def _parse_actions(self, text: str) -> dict:
        if not text: 
            return {"action": "wait", "delay": 5, "_thought": "Пустой ответ"}

        json_block_match = re.search(r'```json\s*(\{.*?\})\s*```', text, re.DOTALL)
        if json_block_match:
            try: return json.loads(json_block_match.group(1))
            except: pass

        try:
            candidates = []
            starts = [m.start() for m in re.finditer(r'\{', text)]
            for start in starts:
                for end in range(len(text), start, -1):
                    substring = text[start:end]
                    try:
                        obj = json.loads(substring)
                        if "action" in obj:
                            candidates.append(obj)
                            break 
                    except: continue
            if candidates:
                return candidates[-1]
        except: pass

        return {"action": "wait", "delay": 10, "_thought": f"Парсинг не удался: {text[:50]}"}

    async def run_loop(self):
        await self.env.start()
        self.is_running = True
        
        print("🌐 Создаю сессию в Z.ai (GLM-5)...")
        self.glm_chat_id = await self.glm.create_chat()
        if not self.glm_chat_id:
            print("❌ Не удалось создать чат в Z.ai! Бот остановлен.")
            return

        print(f"✅ Сессия Z.ai создана (ID: {self.glm_chat_id})")
        print(f"🧠 {self.agent_name} запущен на базе GLM-5.")
        print(f"🖼️ Поддержка изображений: ВКЛЮЧЕНА")
        print(f"⌨️ Реалистичная печать: ВКЛЮЧЕНА")
        print(f"😀 Реакции: ДОСТУПНЫ")
        print(f"💬 Множественные сообщения: ДОСТУПНЫ")

        image_context = None
        
        while self.is_running:
            try:
                screen = await self.env.get_screen_state()
                print(f"\n📱 ЭКРАН:\n{screen}")

                response_text = await self._get_llm_response(screen, image_context)
                image_context = None
                
                if not response_text:
                    print("⚠️ GLM-5 вернул пустоту, жду 5 секунд...")
                    await asyncio.sleep(5)
                    continue

                action = self._parse_actions(response_text)
                act_type = action.get('action')
                thought = action.get('_thought', '...')
                
                print(f"🤖 Мысль: [{thought}]")
                
                # Красивый вывод действия
                if act_type == 'type_message':
                    print(f"🗣 ПИШЕТ: {action.get('text')}")
                elif act_type == 'type_messages':
                    msgs = action.get('messages', [])
                    if isinstance(msgs, list):
                        print(f"🗣 ПИШЕТ {len(msgs)} СООБЩЕНИЙ: {msgs}")
                    else:
                        print(f"🗣 ПИШЕТ: {msgs}")
                elif act_type == 'execute_telethon':
                    print(f"👨‍💻 ИСПОЛНЯЕТ КОД:\n{action.get('code')}")
                elif act_type == 'send_reaction':
                    print(f"😀 СТАВИТ РЕАКЦИЮ: {action.get('emoji')}")
                elif act_type == 'view_image':
                    print(f"🖼️ СМОТРИТ ИЗОБРАЖЕНИЕ")
                elif act_type == 'analyze_image':
                    print(f"🔍 АНАЛИЗИРУЕТ ИЗОБРАЖЕНИЕ...")
                else:
                    print(f"⚡ Действие: {act_type}")

                # Автооткрытие чата если пытаемся написать из меню
                if act_type in ['type_message', 'type_messages', 'send_reaction'] and self.env.current_chat is None:
                    peer = action.get('peer')
                    if not peer:
                        peer_match = re.search(r'ID:\s*(\d+)', screen)
                        if peer_match: peer = int(peer_match.group(1))
                    
                    if peer:
                        await self.env.execute_action({"action": "open_chat", "peer": peer})
                    else:
                        act_type = 'wait'

                # Обработка просмотра изображений
                if act_type == 'view_image':
                    result = await self.env.execute_action(action)
                    print(f"✅ Итог: {result}")
                    self.action_history.append(f"Просмотрел изображение")
                    continue
                
                elif act_type == 'analyze_image':
                    if self.env.last_analyzed_image:
                        img_data = self.env.last_analyzed_image
                        prompt = action.get('prompt', 'Что на этом изображении?')
                        
                        analysis = await self._analyze_image_with_glm(
                            img_data['bytes'],
                            img_data['filename'],
                            prompt
                        )
                        
                        print(f"🤖 [VISION]: {analysis}")
                        image_context = f"Я посмотрел изображение '{img_data['filename']}'. Вот что я вижу:\n{analysis}"
                        self.action_history.append(f"Проанализировал изображение: {analysis[:100]}")
                    else:
                        print("⚠️ Нет загруженного изображения!")
                    continue

                result = await self.env.execute_action(action)
                print(f"✅ Итог: {result}")
                
                self.action_history.append(f"Действие: {act_type}. Мысль: {thought}. Итог: {str(result)[:50]}")
                if len(self.action_history) > 10:
                    self.action_history.pop(0)
                
                # Паузы после действий
                if act_type == 'wait':
                    await asyncio.sleep(min(action.get('delay', 15), 60))
                elif act_type == 'type_message':
                    # Дополнительная пауза после отправки (как человек ждёт ответа)
                    await asyncio.sleep(random.uniform(3.0, 8.0))
                elif act_type == 'type_messages':
                    # После нескольких сообщений ждём подольше
                    await asyncio.sleep(random.uniform(5.0, 12.0))
                elif act_type == 'send_reaction':
                    # После реакции обычно сразу что-то делаешь
                    await asyncio.sleep(random.uniform(1.0, 3.0))
                else:
                    await asyncio.sleep(random.uniform(2.0, 4.0))

            except Exception as e:
                print(f"Global Error: {e}")
                await asyncio.sleep(5)