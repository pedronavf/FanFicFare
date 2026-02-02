from unittest.mock import patch

from fanficfare.fetchers.base_fetcher import FetcherResponse
from fanficfare.fetchers.fetcher_archiveorg_proxy import ArchiveOrgProxyFetcher


def _make_fetcher(config=None):
    config = config or {}

    def get_config(key, default=None):
        return config.get(key, default)

    def get_config_list(key, default=None):
        return config.get(key, default)

    return ArchiveOrgProxyFetcher(get_config, get_config_list)


def test_request_returns_archive_content_when_available():
    fetcher = _make_fetcher()
    archive_response = FetcherResponse(b"archived", "https://example.com", False)

    with patch.object(
        ArchiveOrgProxyFetcher,
        "_try_get_from_archive",
        return_value=archive_response,
    ) as mock_try, patch.object(
        ArchiveOrgProxyFetcher, "_save_to_archive"
    ) as mock_save, patch(
        "fanficfare.fetchers.fetcher_archiveorg_proxy.RequestsFetcher.request"
    ) as mock_request:
        result = fetcher.request("GET", "https://example.com")

    assert result.content == b"archived"
    mock_try.assert_called_once_with("https://example.com", None, None)
    mock_save.assert_not_called()
    mock_request.assert_not_called()


def test_request_falls_back_to_direct_on_miss():
    fetcher = _make_fetcher({"archiveorg_behavior": "fallback"})

    with patch.object(
        ArchiveOrgProxyFetcher, "_try_get_from_archive", return_value=None
    ) as mock_try, patch.object(
        ArchiveOrgProxyFetcher, "_save_to_archive", return_value=True
    ) as mock_save, patch(
        "fanficfare.fetchers.fetcher_archiveorg_proxy.RequestsFetcher.request"
    ) as mock_request:
        mock_request.return_value = FetcherResponse(
            b"direct", "https://example.com", False
        )

        result = fetcher.request("GET", "https://example.com")

    assert result.content == b"direct"
    mock_try.assert_called_once_with("https://example.com", None, None)
    mock_save.assert_called_once_with("https://example.com")
    mock_request.assert_called_once()
