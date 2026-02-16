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
    """Fetcher that retrieves pages from the Wayback Machine.

    Uses the Availability API to find archived snapshots and the id_
    modifier to retrieve raw content without the Wayback toolbar.
    """

    AVAILABILITY_API = "https://archive.org/wayback/available"
    SAVE_API = "https://web.archive.org/save/"
    ARCHIVE_WEB = "https://web.archive.org/web/"

    def __init__(self, getConfig_fn, getConfigList_fn):
        super(ArchiveOrgProxyFetcher, self).__init__(getConfig_fn, getConfigList_fn)

    def _get_target_timestamp(self):
        """Return a Wayback-format timestamp for N days ago."""
        age_days = int(self.getConfig("archiveorg_age_days", 5))
        target_time = time.time() - (age_days * 86400)
        return time.strftime("%Y%m%d%H%M%S", time.gmtime(target_time))

    def _find_in_archive(self, url):
        """Query the Availability API for the snapshot closest to the
        target age.

        Returns (timestamp, available) tuple.  *timestamp* is the
        Wayback timestamp string; *available* is True when a usable
        snapshot was found.
        """
        target_ts = self._get_target_timestamp()
        api_url = "%s?url=%s&timestamp=%s" % (
            self.AVAILABILITY_API,
            url,
            target_ts,
        )
        try:
            response = super(ArchiveOrgProxyFetcher, self).request(
                "GET", api_url
            )
            data = json.loads(response.content)
            snapshot = data.get("archived_snapshots", {}).get("closest")
            if snapshot and snapshot.get("available"):
                return snapshot["timestamp"], True
        except Exception as e:
            logger.debug("Availability API failed: %s", e)
        return None, False

    def _make_raw_url(self, url, timestamp):
        """Build a Wayback id_ URL that returns the original content."""
        return "%s%sid_/%s" % (self.ARCHIVE_WEB, timestamp, url)

    def _save_to_archive(self, url):
        """Request archive.org to save the URL via the Save Page Now API."""
        save_url = "%s%s" % (self.SAVE_API, url)
        try:
            response = super(ArchiveOrgProxyFetcher, self).request(
                "GET", save_url
            )
            if response.content:
                logger.info("Requested archive.org to save URL: %s", url)
                return True
        except Exception as e:
            logger.warning("Failed to save URL to archive.org: %s", e)
        return False

    def _fetch_raw(self, url, timestamp, headers=None, parameters=None):
        """Fetch raw archived content using the id_ modifier."""
        raw_url = self._make_raw_url(url, timestamp)
        return super(ArchiveOrgProxyFetcher, self).request(
            "GET", raw_url, headers, parameters
        )

    def request(self, method, url, headers=None, parameters=None):
        if method != "GET":
            return super(ArchiveOrgProxyFetcher, self).request(
                method, url, headers, parameters
            )

        logger.debug(
            make_log("ArchiveOrgProxyFetcher", method, url, hit="REQ", bar="-")
        )

        behavior = self.getConfig("archiveorg_behavior", "fallback")
        retry_attempts = int(self.getConfig("archiveorg_retry_attempts", 3))
        retry_delay = int(self.getConfig("archiveorg_retry_delay", 30))

        # Step 1: Check archive for existing snapshot
        timestamp, available = self._find_in_archive(url)
        if available:
            try:
                response = self._fetch_raw(url, timestamp, headers, parameters)
                logger.debug(
                    "Retrieved from archive.org (timestamp %s): %s",
                    timestamp,
                    url,
                )
                return FetcherResponse(response.content, url, False)
            except Exception as e:
                logger.warning("Failed to fetch archived content: %s", e)

        # Step 2: Not available in archive
        logger.debug(
            "Archive.org version not available, behavior: %s", behavior
        )

        if behavior == "strict":
            raise exceptions.FailedToDownload(
                "Page not available in archive.org"
            )

        # Non-strict modes: request a save
        save_success = self._save_to_archive(url)

        if behavior == "wait_retry":
            if save_success:
                for attempt in range(retry_attempts):
                    logger.debug(
                        "Waiting %ds before retry %d/%d",
                        retry_delay,
                        attempt + 1,
                        retry_attempts,
                    )
                    time.sleep(retry_delay)
                    timestamp, available = self._find_in_archive(url)
                    if available:
                        try:
                            response = self._fetch_raw(
                                url, timestamp, headers, parameters
                            )
                            logger.debug(
                                "Retrieved from archive.org on retry %d",
                                attempt + 1,
                            )
                            return FetcherResponse(
                                response.content, url, False
                            )
                        except Exception as e:
                            logger.warning("Retry fetch failed: %s", e)

        # Fall back to direct request
        logger.debug("Falling back to direct request: %s", url)
        try:
            response = super(ArchiveOrgProxyFetcher, self).request(
                "GET", url, headers, parameters
            )
            return FetcherResponse(response.content, url, False)
        except Exception as e:
            logger.error("Direct request also failed: %s", e)
            raise exceptions.FailedToDownload(
                "Both archive.org and direct request failed"
            )
