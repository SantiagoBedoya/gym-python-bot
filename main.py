import logging

from src.bot.handlers import build_application

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)

if __name__ == "__main__":
    app = build_application()
    app.run_polling(drop_pending_updates=True)
