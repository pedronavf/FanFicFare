# -*- coding: utf-8 -*-

# Copyright 2025 FanFicFare team
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

import logging
import json
import time

logger = logging.getLogger(__name__)

from .. import exceptions
from .log import make_log
from .base_fetcher import FetcherResponse
from .fetcher_requests import RequestsFetcher


class ArchiveOrgProxyFetcher(RequestsFetcher):
    def __init__(self, getConfig_fn, getConfigList_fn):
        super(ArchiveOrgProxyFetcher, self).__init__(getConfig_fn, getConfigList_fn)

    def _get_archive_url(self, url):
        """Convert URL to archive.org format"""
        return f"https://webcache.googleusercontent.com/search?q=cache:{url}"

    def _save_to_archive(self, url):
        """Request archive.org to save URL"""
        save_url = f"https://web.archive.org/save/{url}"
        try:
            # Use the parent RequestsFetcher to make the save request
            save_response = super(ArchiveOrgProxyFetcher, self).request("GET", save_url)
            if save_response.content:
                logger.info("Requested archive.org to save URL: %s", url)
                return True
        except Exception as e:
            logger.warning("Failed to save URL to archive.org: %s", str(e))
            return False
        return False

    def _try_get_from_archive(self, url, headers=None, parameters=None):
        """Try to get content from archive.org cache"""
        # First try Google cache
        cache_url = f"https://webcache.googleusercontent.com/search?q=cache:{url}"
        try:
            response = super(ArchiveOrgProxyFetcher, self).request(
                "GET", cache_url, headers, parameters
            )

            if response.content and len(response.content) > 1000:
                content_str = response.content.decode("utf-8", errors="ignore")
                if "cache:" not in content_str.lower() and "404" not in content_str:
                    logger.debug("Successfully retrieved from Google cache: %s", url)
                    return response
        except Exception as e:
            logger.debug("Google cache failed: %s", str(e))

        # Try direct archive.org
        direct_archive_url = f"https://web.archive.org/web/*/{url}"
        try:
            response = super(ArchiveOrgProxyFetcher, self).request(
                "GET", direct_archive_url, headers, parameters
            )

            if response.content and len(response.content) > 1000:
                content_str = response.content.decode("utf-8", errors="ignore")
                if (
                    "web.archive.org" in content_str
                    and "wayback" not in content_str.lower()
                ):
                    logger.debug("Successfully retrieved from archive.org: %s", url)
                    return response
        except Exception as e:
            logger.debug("Direct archive.org failed: %s", str(e))

        return None

    def request(self, method, url, headers=None, parameters=None):
        if method != "GET":
            # For POST requests, use the regular fetcher
            return super(ArchiveOrgProxyFetcher, self).request(
                method, url, headers, parameters
            )

        logger.debug(
            make_log("ArchiveOrgProxyFetcher", method, url, hit="REQ", bar="-")
        )

        # Get configuration
        behavior = self.getConfig("archiveorg_behavior", "fallback")
        retry_attempts = int(self.getConfig("archiveorg_retry_attempts", 3))
        retry_delay = int(self.getConfig("archiveorg_retry_delay", 30))

        # First try to get from archive.org
        archive_response = self._try_get_from_archive(url, headers, parameters)
        if archive_response:
            return FetcherResponse(archive_response.content, url, False)

        logger.debug("Archive.org version not available, behavior: %s", behavior)

        # Request to save the page
        save_success = self._save_to_archive(url)
        if not save_success:
            logger.warning("Failed to request archive.org to save page")

        # Handle different behaviors
        if behavior == "fallback":
            # Save to archive.org and immediately fall back to direct request
            logger.debug("Falling back to direct request: %s", url)
            try:
                direct_response = super(ArchiveOrgProxyFetcher, self).request(
                    "GET", url, headers, parameters
                )
                return FetcherResponse(direct_response.content, url, False)
            except Exception as e:
                logger.error("Direct request also failed: %s", str(e))
                raise exceptions.FailedToDownload(
                    "Both archive.org and direct request failed"
                )

        elif behavior in ["wait_retry", "strict"]:
            # Save to archive.org, wait and retry
            if save_success:  # Only wait if save request was successful
                logger.debug(
                    "Waiting %d seconds before retrying archive.org", retry_delay
                )
                time.sleep(retry_delay)

            for attempt in range(retry_attempts):
                logger.debug(
                    "Retry attempt %d/%d for archive.org", attempt + 1, retry_attempts
                )
                archive_response = self._try_get_from_archive(url, headers, parameters)
                if archive_response:
                    logger.debug(
                        "Successfully retrieved from archive.org on retry %d",
                        attempt + 1,
                    )
                    return FetcherResponse(archive_response.content, url, False)

                if attempt < retry_attempts - 1:
                    logger.debug("Waiting %d seconds before next retry", retry_delay)
                    time.sleep(retry_delay)

            # After all retries failed
            if behavior == "strict":
                # Fail without fallback
                logger.error(
                    "Archive.org not available after %d retries, strict mode - failing",
                    retry_attempts,
                )
                raise exceptions.FailedToDownload(
                    "Archive.org page not available after save and retries"
                )
            else:  # wait_retry
                # Fall back to direct request after retries
                logger.debug(
                    "Archive.org not available after %d retries, falling back to direct request",
                    retry_attempts,
                )
                try:
                    direct_response = super(ArchiveOrgProxyFetcher, self).request(
                        "GET", url, headers, parameters
                    )
                    return FetcherResponse(direct_response.content, url, False)
                except Exception as e:
                    logger.error("Direct request also failed: %s", str(e))
                    raise exceptions.FailedToDownload(
                        "Both archive.org and direct request failed"
                    )

        else:
            # Unknown behavior, default to fallback
            logger.warning(
                "Unknown archiveorg_behavior '%s', defaulting to fallback", behavior
            )
            try:
                direct_response = super(ArchiveOrgProxyFetcher, self).request(
                    "GET", url, headers, parameters
                )
                return FetcherResponse(direct_response.content, url, False)
            except Exception as e:
                logger.error("Direct request failed: %s", str(e))
                raise exceptions.FailedToDownload(
                    "Both archive.org and direct request failed"
                )
