"""Small client for the Cosmic content API.

Reads and writes objects at https://api.cosmicjs.com/v3. Media upload is a
different host and is not wrapped here.
"""

from __future__ import annotations

import json
import os
import warnings
from typing import Any, Callable, Mapping, Optional, Sequence, Union
from urllib import error, parse, request

Props = Union[str, Sequence[str]]
TokenSource = Union[str, Callable[[], str]]


class CosmicError(Exception):
    def __init__(self, status: int, payload: Any):
        self.status = status
        self.payload = payload
        super().__init__(f"HTTP {status}: {payload}")


class Bucket:
    def __init__(
        self,
        bucket_slug: str,
        read_key: Optional[str] = None,
        write_key: Optional[str] = None,
        api_url: str = "https://api.cosmicjs.com/v3",
        opener=None,
        token: Optional[TokenSource] = None,
    ):
        """Create a Bucket client.

        ``token`` is a scoped API token (``cos_...``), or a function that
        returns one, called before every request. When set, it authenticates
        every call and the Bucket keys are not used.
        """
        if not bucket_slug:
            raise ValueError("bucket_slug is required")
        self.bucket_slug = bucket_slug
        self.read_key = read_key
        self.write_key = write_key
        self.token = token
        self.api_url = api_url.rstrip("/")
        self._opener = opener or request.urlopen
        if token is not None and (read_key or write_key):
            warnings.warn(
                "Both token and Bucket keys are set; the token is used and the keys are ignored.",
                stacklevel=2,
            )

    @classmethod
    def from_env(cls, **kwargs) -> "Bucket":
        """Create a client from COSMIC_BUCKET_SLUG and COSMIC_TOKEN.

        Falls back to COSMIC_READ_KEY and COSMIC_WRITE_KEY when COSMIC_TOKEN is
        not set. Keyword arguments override the environment.
        """
        token = os.environ.get("COSMIC_TOKEN") or None
        config = {"bucket_slug": os.environ.get("COSMIC_BUCKET_SLUG", "")}
        if token:
            config["token"] = token
        else:
            config["read_key"] = os.environ.get("COSMIC_READ_KEY") or None
            config["write_key"] = os.environ.get("COSMIC_WRITE_KEY") or None
        config.update(kwargs)
        return cls(**config)

    def find(
        self,
        query: Optional[Mapping[str, Any]] = None,
        *,
        props: Optional[Props] = None,
        limit: Optional[int] = None,
        skip: Optional[int] = None,
        depth: Optional[int] = None,
        locale: Optional[str] = None,
        status: Optional[str] = None,
    ) -> dict:
        params: dict[str, str] = {}
        if self.token is None and self.read_key:
            params["read_key"] = self.read_key
        body = dict(query or {})
        if locale:
            body["locale"] = locale
        if body:
            params["query"] = json.dumps(body, separators=(",", ":"))
        if props:
            params["props"] = props if isinstance(props, str) else ",".join(props)
        if limit is not None:
            params["limit"] = str(limit)
        if skip is not None:
            params["skip"] = str(skip)
        if depth is not None:
            params["depth"] = str(depth)
        if status:
            params["status"] = status
        return self._request("GET", "/objects", params)

    def find_one(self, query: Mapping[str, Any], **kwargs) -> dict:
        data = self.find(query, limit=1, **kwargs)
        objects = data.get("objects") or []
        return {"object": objects[0] if objects else None}

    def insert_one(self, obj: Mapping[str, Any]) -> dict:
        return self._request("POST", "/objects", body=dict(obj), write=True)

    def update_one(self, object_id: str, updates: Mapping[str, Any]) -> dict:
        return self._request(
            "PATCH",
            f"/objects/{parse.quote(object_id)}",
            body=dict(updates),
            write=True,
        )

    def delete_one(self, object_id: str, trigger_webhook: bool = False) -> dict:
        params = {"trigger_webhook": "true"} if trigger_webhook else None
        return self._request(
            "DELETE",
            f"/objects/{parse.quote(object_id)}",
            params,
            write=True,
        )

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Mapping[str, str]] = None,
        body: Optional[Mapping[str, Any]] = None,
        write: bool = False,
    ) -> dict:
        query = parse.urlencode(params or {})
        url = f"{self.api_url}/buckets/{parse.quote(self.bucket_slug)}{path}"
        if query:
            url = f"{url}?{query}"
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self.token is not None:
            headers["Authorization"] = f"Bearer {self._resolve_token()}"
        elif write:
            if not self.write_key:
                raise ValueError("write_key is required for this call")
            headers["Authorization"] = f"Bearer {self.write_key}"
        req = request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener(req, timeout=30) as response:
                raw = response.read().decode()
        except error.HTTPError as exc:
            raw = exc.read().decode()
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {"message": raw}
            raise CosmicError(exc.code, payload) from None
        if not raw:
            return {}
        return json.loads(raw)

    def _resolve_token(self) -> str:
        token = self.token() if callable(self.token) else self.token
        if not isinstance(token, str) or not token.strip():
            raise ValueError("token should be a non-empty string")
        return token.strip()
