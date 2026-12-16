"""OCR and retrieval workflow for a scanned marketplace order document."""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiHttp:
    def __init__(self, key: str | None = None, opener: Callable[..., Any] = urlopen):
        self.key = key or os.environ["INFRAI_API_KEY"]
        self.base_url = "https://api.infrai.cc/v1"
        self._opener = opener

    def post(self, path: str, body: dict[str, Any], request_id: str) -> dict[str, Any]:
        payload = json.dumps(body).encode("utf-8")
        for attempt in range(4):
            request = Request(
                self.base_url + path,
                data=payload,
                method="POST",
                headers={
                    "Authorization": f"Bearer {self.key}",
                    "Content-Type": "application/json",
                    "X-Idempotency-Key": request_id,
                },
            )
            try:
                response = self._opener(request, timeout=30)
                status = getattr(response, "status", 200)
                envelope = json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                status = exc.code
                envelope = json.loads(exc.read().decode("utf-8"))
                if status == 429 and attempt < 3:
                    retry_after = exc.headers.get("Retry-After")
                    time.sleep(float(retry_after) if retry_after else 2**attempt)
                    continue
                raise InfraiError(envelope.get("error", {}).get("code", "HTTP_ERROR"), envelope.get("error"), status)
            except (URLError, TimeoutError) as exc:
                if attempt == 3:
                    raise RuntimeError("Infrai transport request failed") from exc
                time.sleep(2**attempt)
                continue
            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(error.get("code", "REQUEST_REJECTED"), error, status)
            return envelope.get("data") or {}
        raise RuntimeError("request retry budget exhausted")


@dataclass(frozen=True)
class OrderDocument:
    order_id: str
    seller_id: str
    buyer_id: str
    pdf: str


def buyer_update(text: str) -> str:
    """Turn extracted marketplace language into the update shown to a buyer."""
    lowered = text.lower()
    if "shipped" in lowered or "dispatch" in lowered:
        return "handed_to_carrier"
    if "packed" in lowered or "ready" in lowered:
        return "packed"
    return "needs_review"


def process_order(document: OrderDocument, client: InfraiHttp, collection: str) -> dict[str, Any]:
    request_id = hashlib.sha256(document.order_id.encode("utf-8")).hexdigest()
    ocr = client.post("/v1/pdf/ocr", {"pdf": document.pdf, "lang": "eng", "quality": "balanced"}, request_id)
    text = str(ocr.get("text", ""))
    status = buyer_update(text)

    from openai import OpenAI

    embedding_client = OpenAI(api_key=client.key, base_url="https://api.infrai.cc/v1")
    embedding = embedding_client.embeddings.create(input=text, model="text-embedding-3-small").data[0].embedding
    client.post(
        "/v1/vector/upsert",
        {"collection": collection, "vectors": [{"id": document.order_id, "values": embedding, "metadata": {"order_id": document.order_id, "seller_id": document.seller_id, "buyer_id": document.buyer_id, "text": text}}]},
        request_id,
    )
    matches = client.post(
        "/v1/vector/query",
        {"collection": collection, "embedding": embedding, "top_k": 3, "include_metadata": True},
        request_id,
    )
    return {"order_id": document.order_id, "buyer_update": status, "text": text, "matches": matches}


def main() -> None:
    document = OrderDocument(
        order_id=os.environ["ORDER_ID"],
        seller_id=os.environ["SELLER_ID"],
        buyer_id=os.environ["BUYER_ID"],
        pdf=os.environ["ORDER_PDF"],
    )
    result = process_order(document, InfraiHttp(), os.environ["INFRAI_COLLECTION"])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
