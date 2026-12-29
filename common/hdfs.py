"""Minimal WebHDFS client. No Hadoop installation needed in Python services."""

import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HDFS:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or os.environ.get("WEBHDFS_URL", "http://namenode:9870")).rstrip("/")

    def url(self, path: str, op: str, **params) -> str:
        return f"{self.base_url}/webhdfs/v1{path}?{urlencode({'op': op, 'user.name': 'hadoop', **params})}"

    def request(self, path: str, op: str, method: str = "GET", **params) -> dict:
        with urlopen(Request(self.url(path, op, **params), method=method), timeout=5) as response:
            return json.load(response)

    def mkdir(self, path: str) -> None:
        result = self.request(path, "MKDIRS", "PUT", permission="777")
        if not result.get("boolean"):
            raise RuntimeError(f"HDFS could not create {path}")

    def publish(self, filename: str, payload: bytes) -> None:
        """Finish writing outside the watched directory, then rename atomically.

        A stable filename makes retries idempotent if a response was lost.
        """
        pending = f"/farm/staging/{filename}"
        destination = f"/farm/raw/{filename}"
        try:
            self.request(destination, "GETFILESTATUS")
            return
        except HTTPError as exc:
            if exc.code != 404:
                raise
        opener = build_opener(NoRedirect())
        try:
            opener.open(Request(self.url(pending, "CREATE", overwrite="true"), method="PUT"), timeout=5)
            raise RuntimeError("Expected a WebHDFS DataNode redirect")
        except HTTPError as exc:
            if exc.code != 307:
                raise
            location = exc.headers["Location"]
        with urlopen(
            Request(
                location, data=payload, method="PUT", headers={"Content-Type": "application/octet-stream"}
            ),
            timeout=10,
        ) as response:
            if response.status != 201:
                raise RuntimeError("HDFS did not acknowledge the upload")
        result = self.request(pending, "RENAME", "PUT", destination=destination)
        if not result.get("boolean"):
            raise RuntimeError("HDFS could not publish the completed batch")
