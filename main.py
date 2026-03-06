import asyncio
from agent_brain import TelegramAIBrain

async def main():
    agent = TelegramAIBrain(agent_name="Антон")
    
    # Запускаем бесконечный цикл жизни ИИ
    await agent.run_loop()

if __name__ == "__main__":
    # Фикс для Windows (чтобы Telethon работал стабильно)
    import sys
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 Бот остановлен вручную (Ctrl+C). До свидания!")