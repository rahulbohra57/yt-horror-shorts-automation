import pytest
from unittest.mock import patch, MagicMock
from app.services.youtube_service import YouTubeService


@pytest.fixture
def yt():
    return YouTubeService(client_id="test_id", client_secret="test_secret", refresh_token="test_token")


def test_build_metadata(yt):
    seo = {
        "title": "She Found a Locked Box After 20 Years #shorts",
        "description": "A mystery story.\n\nSubscribe for more.",
        "tags": ["#shorts", "#mystery", "#viral"]
    }
    body = yt._build_request_body(seo, privacy="public")
    assert body["snippet"]["title"] == seo["title"]
    assert body["snippet"]["categoryId"] == "22"
    assert body["status"]["privacyStatus"] == "public"
    assert "#shorts" in body["snippet"]["tags"]


def test_missing_credentials_raises():
    bad = YouTubeService(client_id="", client_secret="", refresh_token="")
    with pytest.raises(ValueError, match="credentials"):
        bad.upload("/tmp/fake.mp4", {})


def test_upload_calls_execute(yt):
    mock_service = MagicMock()
    mock_request = MagicMock()
    mock_request.next_chunk.return_value = (None, {"id": "abc123"})
    mock_service.videos.return_value.insert.return_value = mock_request

    with patch.object(yt, "_get_service", return_value=mock_service), \
         patch("os.path.getsize", return_value=1024), \
         patch("builtins.open", MagicMock()):
        result = yt.upload("/tmp/fake.mp4", {
            "title": "Test #shorts",
            "description": "Test desc",
            "tags": ["#shorts"]
        })
    assert result == "https://youtube.com/shorts/abc123"


def test_title_truncated_at_100_chars(yt):
    seo = {"title": "A" * 150, "description": "", "tags": []}
    body = yt._build_request_body(seo)
    assert len(body["snippet"]["title"]) <= 100


from googleapiclient.errors import HttpError


def _http_error(status: int) -> HttpError:
    resp = MagicMock()
    resp.status = status
    return HttpError(resp, b"forbidden")


def _processing(status: str) -> dict:
    return {"items": [{"processingDetails": {"processingStatus": status}}]}


def _set_thumbnail(yt, svc, **kwargs):
    with patch.object(yt, "_get_service", return_value=svc), \
         patch("app.services.youtube_service.sleep") as sleep, \
         patch("app.services.youtube_service.MediaFileUpload"):
        result = yt.set_thumbnail("abc", "/tmp/t.jpg", **kwargs)
    return result, sleep


def test_set_thumbnail_waits_for_processing_then_sets(yt):
    svc = MagicMock()
    svc.videos.return_value.list.return_value.execute.side_effect = [_processing("processing"), _processing("succeeded")]
    result, _ = _set_thumbnail(yt, svc)
    assert result is True
    assert svc.videos.return_value.list.return_value.execute.call_count == 2
    assert svc.thumbnails.return_value.set.call_args.kwargs["videoId"] == "abc"


def test_set_thumbnail_403_returns_false(yt):
    svc = MagicMock()
    svc.videos.return_value.list.return_value.execute.return_value = _processing("succeeded")
    svc.thumbnails.return_value.set.return_value.execute.side_effect = _http_error(403)
    result, _ = _set_thumbnail(yt, svc)
    assert result is False


def test_set_thumbnail_retries_server_errors(yt):
    svc = MagicMock()
    svc.videos.return_value.list.return_value.execute.return_value = _processing("succeeded")
    svc.thumbnails.return_value.set.return_value.execute.side_effect = [_http_error(503), {"items": []}]
    result, _ = _set_thumbnail(yt, svc)
    assert result is True


def test_set_thumbnail_wait_is_bounded(yt):
    svc = MagicMock()
    svc.videos.return_value.list.return_value.execute.return_value = _processing("processing")
    result, sleep = _set_thumbnail(yt, svc, wait_seconds=60)
    assert sum(c.args[0] for c in sleep.call_args_list) <= 60
    assert svc.thumbnails.return_value.set.called and result is True


def test_set_thumbnail_still_tries_when_status_check_fails(yt):
    svc = MagicMock()
    svc.videos.return_value.list.return_value.execute.side_effect = _http_error(403)
    result, _ = _set_thumbnail(yt, svc)
    assert svc.thumbnails.return_value.set.called and result is True


def test_set_thumbnail_never_raises(yt):
    with patch.object(yt, "_get_service", side_effect=RuntimeError("no creds")):
        assert yt.set_thumbnail("abc", "/tmp/t.jpg") is False
