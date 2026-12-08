from __future__ import annotations

import hashlib
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SourceError(RuntimeError):
    pass


@dataclass(frozen=True)
class SourceDocument:
    url: str
    content: bytes
    sha256: str

    def json(self) -> Any:
        try:
            return json.loads(self.content)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SourceError(f"invalid JSON from {self.url}: {exc}") from exc


def fetch_document(url: str, timeout: float = 30.0) -> SourceDocument:
    request = urllib.request.Request(url, headers={"User-Agent": "WeishuDataETL/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content = response.read()
    except (OSError, TimeoutError) as exc:
        raise SourceError(f"failed to fetch {url}: {exc}") from exc
    return SourceDocument(url=url, content=content, sha256=hashlib.sha256(content).hexdigest())


def load_document(path: Path) -> SourceDocument:
    content = path.read_bytes()
    return SourceDocument(url=path.resolve().as_uri(), content=content, sha256=hashlib.sha256(content).hexdigest())
