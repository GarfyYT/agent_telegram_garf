# --- START OF FILE nim_client.py ---
import aiohttp
import json
import time
import uuid
import hmac
import hashlib
import base64
import os

class AsyncGLM5Client:
    def __init__(self, token, secret_salt):
        self.token = token
        self.secret_salt = secret_salt
        self.user_id = self._extract_user_id(token)
        self.base_url = "https://chat.z.ai/api"
        
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Origin": "https://chat.z.ai",
            "Referer": "https://chat.z.ai/",
            "X-FE-Version": "prod-fe-1.0.250",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Authorization": f"Bearer {token}"
        }

    def _extract_user_id(self, token):
        try:
            payload = token.split(".")[1]
            padded = payload + "=" * ((4 - len(payload) % 4) % 4)
            data = json.loads(base64.urlsafe_b64decode(padded))
            return data.get("id", "")
        except:
            return ""

    def _build_n_prefix(self, req_id, timestamp_ms):
        i_dict = {
            "timestamp": timestamp_ms,
            "requestId": req_id,
            "user_id": self.user_id
        }
        sorted_keys = sorted(i_dict.keys())
        flat_list = []
        for k in sorted_keys:
            flat_list.append(k)
            flat_list.append(str(i_dict[k]))
        return ",".join(flat_list)

    def _generate_signature(self, prompt, timestamp_ms, req_id):
        prefix_n = self._build_n_prefix(req_id, timestamp_ms)
        b64_prompt = base64.b64encode(prompt.encode('utf-8')).decode('utf-8')
        data_to_sign = f"{prefix_n}|{b64_prompt}|{timestamp_ms}"
        time_window = str(int(timestamp_ms) // 300000)
        
        dynamic_key = hmac.new(self.secret_salt, time_window.encode('utf-8'), hashlib.sha256).hexdigest()
        final_signature = hmac.new(dynamic_key.encode('utf-8'), data_to_sign.encode('utf-8'), hashlib.sha256).hexdigest()
        return final_signature

    async def create_chat(self):
        url = f"{self.base_url}/v1/chats/new"
        payload = {
            "chat": {
                "id": "", "title": "New Chat", "models": ["glm-5"],
                "params": {}, "history": {"messages": {}, "currentId": None},
                "flags": []
            },
            "enable_thinking": False
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=self.headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("id")
                else:
                    text = await resp.text()
                    print(f"[-] Ошибка создания чата: {text}")
                    return None

    async def upload_file(self, file_path):
        """Загружает файл (изображение) в Z.ai и возвращает метаданные"""
        url = f"{self.base_url}/v1/files/"
        filename = os.path.basename(file_path)
        
        # Определяем content type
        content_type = "application/octet-stream"
        ext = filename.lower().split('.')[-1] if '.' in filename else ''
        if ext in ('png', 'jpg', 'jpeg', 'webp', 'gif'):
            content_type = f"image/{ext if ext != 'jpg' else 'jpeg'}"
        
        headers = {
            "User-Agent": self.headers["User-Agent"],
            "Accept": "application/json",
            "Origin": "https://chat.z.ai",
            "Referer": "https://chat.z.ai/",
            "X-FE-Version": "prod-fe-1.0.250",
            "Authorization": f"Bearer {self.token}"
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                with open(file_path, "rb") as f:
                    form_data = aiohttp.FormData()
                    form_data.add_field('file', f, filename=filename, content_type=content_type)
                    
                    async with session.post(url, headers=headers, data=form_data) as resp:
                        if resp.status == 200:
                            result = await resp.json()
                            print(f"✅ Файл загружен: {filename}")
                            return result
                        else:
                            text = await resp.text()
                            print(f"❌ Ошибка загрузки файла ({resp.status}): {text}")
                            return None
        except Exception as e:
            print(f"❌ Ошибка загрузки файла: {e}")
            return None

    async def upload_file_bytes(self, file_bytes: bytes, filename: str):
        """Загружает файл из байтов в Z.ai и возвращает метаданные"""
        url = f"{self.base_url}/v1/files/"
        
        # Определяем content type
        content_type = "application/octet-stream"
        ext = filename.lower().split('.')[-1] if '.' in filename else ''
        if ext in ('png', 'jpg', 'jpeg', 'webp', 'gif'):
            content_type = f"image/{ext if ext != 'jpg' else 'jpeg'}"
        
        headers = {
            "User-Agent": self.headers["User-Agent"],
            "Accept": "application/json",
            "Origin": "https://chat.z.ai",
            "Referer": "https://chat.z.ai/",
            "X-FE-Version": "prod-fe-1.0.250",
            "Authorization": f"Bearer {self.token}"
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                form_data = aiohttp.FormData()
                form_data.add_field('file', file_bytes, filename=filename, content_type=content_type)
                
                async with session.post(url, headers=headers, data=form_data) as resp:
                    if resp.status == 200:
                        result = await resp.json()
                        print(f"✅ Файл загружен из байтов: {filename}")
                        return result
                    else:
                        text = await resp.text()
                        print(f"❌ Ошибка загрузки файла ({resp.status}): {text}")
                        return None
        except Exception as e:
            print(f"❌ Ошибка загрузки файла: {e}")
            return None

    async def send_message(self, chat_id, prompt, chat_history, parent_id, file_metadata=None):
        """Отправляет сообщение в GLM-5 с опциональным файлом (изображением)"""
        url = f"{self.base_url}/v2/chat/completions"
        timestamp_ms = str(int(time.time() * 1000))
        msg_id = str(uuid.uuid4())
        bot_msg_id = str(uuid.uuid4())
        req_id = str(uuid.uuid4())
        
        signature = self._generate_signature(prompt, timestamp_ms, req_id)
        
        params = {
            "timestamp": timestamp_ms, "requestId": req_id, "user_id": self.user_id,
            "version": "0.0.1", "platform": "web", "token": self.token,
            "language": "ru-RU", "languages": "ru-RU,ru,en-US,en",
            "timezone": "Europe/Moscow", "cookie_enabled": "true",
            "screen_width": "1920", "screen_height": "1080", "screen_resolution": "1920x1080",
            "viewport_height": "914", "viewport_width": "1357", "viewport_size": "1357x914",
            "color_depth": "32", "pixel_ratio": "1", "host": "chat.z.ai",
            "hostname": "chat.z.ai", "protocol": "https:", "is_mobile": "false",
            "is_touch": "false", "max_touch_points": "0", "browser_name": "Chrome",
            "os_name": "Windows", "signature_timestamp": timestamp_ms
        }
        
        req_headers = self.headers.copy()
        req_headers["X-Signature"] = signature
        req_headers["Accept"] = "text/event-stream"
        
        # Добавляем текущий промпт к истории
        messages_to_send = chat_history + [{"role": "user", "content": prompt}]
        
        payload = {
            "stream": True, "model": "glm-5", "messages": messages_to_send,
            "signature_prompt": prompt, "params": {}, "extra": {},
            "features": {
                "image_generation": False, "web_search": False,
                "auto_web_search": False, "preview_mode": True,
                "flags": [], "enable_thinking": True
            },
            "variables": {
                "{{USER_NAME}}": "User", "{{USER_LOCATION}}": "Unknown",
                "{{CURRENT_DATETIME}}": time.strftime("%Y-%m-%d %H:%M:%S"),
                "{{CURRENT_DATE}}": time.strftime("%Y-%m-%d"),
                "{{CURRENT_TIME}}": time.strftime("%H:%M:%S"),
                "{{CURRENT_WEEKDAY}}": time.strftime("%A"),
                "{{CURRENT_TIMEZONE}}": "Europe/Moscow", "{{USER_LANGUAGE}}": "ru-RU"
            },
            "chat_id": chat_id, "id": bot_msg_id,
            "current_user_message_id": msg_id,
            "current_user_message_parent_id": parent_id,
            "background_tasks": {"title_generation": True, "tags_generation": True}
        }

        # Добавляем информацию о файле если есть
        if file_metadata:
            is_image = "image" in file_metadata.get("meta", {}).get("content_type", "")
            media_type = "image" if is_image else "doc"
            payload["files"] = [{
                "type": media_type, 
                "file": file_metadata, 
                "id": file_metadata["id"],
                "url": f"/api/v1/files/{file_metadata['id']}", 
                "name": file_metadata["filename"],
                "status": "uploaded", 
                "size": file_metadata.get("meta", {}).get("size", 0),
                "error": "", 
                "itemId": str(uuid.uuid4()), 
                "media": media_type, 
                "ref_user_msg_id": msg_id
            }]

        full_bot_response = ""
        
        async with aiohttp.ClientSession() as session:
            async with session.post(url, params=params, headers=req_headers, json=payload) as resp:
                if resp.status != 200:
                    err = await resp.text()
                    print(f"[-] Ошибка API ({resp.status}): {err}")
                    return None, parent_id

                # Читаем SSE поток асинхронно
                async for line in resp.content:
                    if line:
                        decoded = line.decode('utf-8').strip()
                        if decoded.startswith("data:"):
                            json_start = decoded.find("{")
                            if json_start != -1:
                                json_str = decoded[json_start:]
                                try:
                                    data = json.loads(json_str)
                                    payload_data = data.get("data", {})
                                    phase = payload_data.get("phase", "")
                                    
                                    if phase in ["thinking", "tool_calls"] and "delta_content" in payload_data:
                                        continue
                                    
                                    if "edit_content" in payload_data:
                                        edit_str = payload_data["edit_content"]
                                        if "</details>" in edit_str:
                                            clean_start = edit_str.split("</details>")[-1].lstrip('\n')
                                            full_bot_response += clean_start
                                        else:
                                            full_bot_response += edit_str
                                            
                                    elif "delta_content" in payload_data and phase == "answer":
                                        full_bot_response += payload_data["delta_content"]

                                except json.JSONDecodeError:
                                    pass
                            elif "[DONE]" in decoded:
                                break
                                
        return full_bot_response.strip(), bot_msg_id