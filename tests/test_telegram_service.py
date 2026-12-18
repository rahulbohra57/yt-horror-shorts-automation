import asyncio
from unittest.mock import AsyncMock, patch

from app.services.telegram_service import TelegramService


def _service():
    tg = TelegramService(bot_token="token", chat_id="42")
    tg.send = AsyncMock()
    tg.send_photo = AsyncMock()
    return tg


def test_notify_uploaded_with_thumbnail_sends_photo_and_status():
    tg = _service()
    asyncio.run(tg.notify_uploaded("Never Whistle #Shorts", "https://youtube.com/shorts/abc", "horror",
                                   thumbnail_path="/tmp/t.jpg", thumbnail_set=True))
    tg.send.assert_not_called()
    path, caption = tg.send_photo.call_args.args
    assert path == "/tmp/t.jpg"
    assert "Never Whistle #Shorts" in caption and "https://youtube.com/shorts/abc" in caption
    assert "Thumbnail set on YouTube" in caption


def test_notify_uploaded_says_when_thumbnail_was_not_set():
    tg = _service()
    asyncio.run(tg.notify_uploaded("T", "https://youtube.com/shorts/abc", "horror",
                                   thumbnail_path="/tmp/t.jpg", thumbnail_set=False))
    assert "Thumbnail not set: upload this image in the YouTube app" in tg.send_photo.call_args.args[1]


def test_notify_uploaded_without_thumbnail_sends_text():
    tg = _service()
    asyncio.run(tg.notify_uploaded("T", "https://youtube.com/shorts/abc", "horror"))
    tg.send_photo.assert_not_called()
    assert "Video uploaded" in tg.send.call_args.args[0]


def test_send_photo_disabled_without_token():
    tg = TelegramService(bot_token="", chat_id="")
    with patch("app.services.telegram_service.httpx.AsyncClient") as client:
        asyncio.run(tg.send_photo("/tmp/t.jpg", "caption"))
    client.assert_not_called()


def test_send_photo_falls_back_to_text_on_error(tmp_path):
    tg = TelegramService(bot_token="token", chat_id="42")
    tg.send = AsyncMock()
    asyncio.run(tg.send_photo(str(tmp_path / "missing.jpg"), "caption"))
    tg.send.assert_awaited_once_with("caption")
