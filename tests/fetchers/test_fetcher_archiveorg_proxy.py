import json
from unittest.mock import patch

import pytest

from fanficfare.fetchers.base_fetcher import FetcherResponse
from fanficfare.fetchers.fetcher_archiveorg_proxy import ArchiveOrgProxyFetcher
from fanficfare import exceptions


def _make_fetcher(config=None):
    config = config or {}

    def get_config(key, default=None):
        return config.get(key, default)

    def get_config_list(key, default=None):
        return config.get(key, default)

    return ArchiveOrgProxyFetcher(get_config, get_config_list)


def _availability_response(timestamp="20250730120000", available=True):
    """Build a FetcherResponse that mimics the Availability API."""
    if available:
        body = {
            "archived_snapshots": {
                "closest": {
                    "available": True,
                    "url": "https://web.archive.org/web/%s/https://example.com" % timestamp,
                    "timestamp": timestamp,
                    "status": "200",
                }
            }
        }
    else:
        body = {"archived_snapshots": {}}
    return FetcherResponse(json.dumps(body).encode(), None, False)


def _raw_response(content=b"archived content"):
    return FetcherResponse(content, "https://example.com", False)


def test_request_returns_archive_content_when_available():
    fetcher = _make_fetcher()

    with patch.object(
        ArchiveOrgProxyFetcher, "_find_in_archive", return_value=("20250730120000", True)
    ), patch.object(
        ArchiveOrgProxyFetcher, "_fetch_raw", return_value=_raw_response()
    ) as mock_fetch, patch.object(
        ArchiveOrgProxyFetcher, "_save_to_archive"
    ) as mock_save:
        result = fetcher.request("GET", "https://example.com")

    assert result.content == b"archived content"
    mock_fetch.assert_called_once()
    mock_save.assert_not_called()


def test_request_falls_back_to_direct_on_miss():
    fetcher = _make_fetcher({"archiveorg_behavior": "fallback"})

    with patch.object(
        ArchiveOrgProxyFetcher, "_find_in_archive", return_value=(None, False)
    ), patch.object(
        ArchiveOrgProxyFetcher, "_save_to_archive", return_value=True
    ) as mock_save, patch(
        "fanficfare.fetchers.fetcher_archiveorg_proxy.RequestsFetcher.request"
    ) as mock_request:
        mock_request.return_value = FetcherResponse(
            b"direct", "https://example.com", False
        )

        result = fetcher.request("GET", "https://example.com")

    assert result.content == b"direct"
    mock_save.assert_called_once_with("https://example.com")
    mock_request.assert_called_once()


def test_strict_does_not_save_and_raises():
    fetcher = _make_fetcher({"archiveorg_behavior": "strict"})

    with patch.object(
        ArchiveOrgProxyFetcher, "_find_in_archive", return_value=(None, False)
    ), patch.object(
        ArchiveOrgProxyFetcher, "_save_to_archive"
    ) as mock_save:
        with pytest.raises(exceptions.FailedToDownload):
            fetcher.request("GET", "https://example.com")

    mock_save.assert_not_called()


def test_find_in_archive_parses_availability_api():
    fetcher = _make_fetcher({"archiveorg_age_days": "5"})

    with patch(
        "fanficfare.fetchers.fetcher_archiveorg_proxy.RequestsFetcher.request"
    ) as mock_request:
        mock_request.return_value = _availability_response("20250728000000")
        timestamp, available = fetcher._find_in_archive("https://example.com")

    assert available is True
    assert timestamp == "20250728000000"


def test_find_in_archive_returns_false_on_miss():
    fetcher = _make_fetcher()

    with patch(
        "fanficfare.fetchers.fetcher_archiveorg_proxy.RequestsFetcher.request"
    ) as mock_request:
        mock_request.return_value = _availability_response(available=False)
        timestamp, available = fetcher._find_in_archive("https://example.com")

    assert available is False
    assert timestamp is None


def test_make_raw_url():
    fetcher = _make_fetcher()
    url = fetcher._make_raw_url("https://example.com/page", "20250730120000")
    assert url == "https://web.archive.org/web/20250730120000id_/https://example.com/page"


def test_post_requests_pass_through():
    fetcher = _make_fetcher()

    with patch(
        "fanficfare.fetchers.fetcher_archiveorg_proxy.RequestsFetcher.request"
    ) as mock_request:
        mock_request.return_value = FetcherResponse(
            b"post response", "https://example.com", False
        )
        result = fetcher.request("POST", "https://example.com")

    assert result.content == b"post response"
