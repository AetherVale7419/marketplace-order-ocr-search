# Turn a scanned order into a buyer update

Marketplace sellers often receive a PDF that is really a photograph of a packing slip. This small Python service turns that scan into searchable text, keeps the seller and buyer identifiers beside it, and produces the next buyer-facing handoff state.

The concrete path is `OrderDocument` -> `pdf.ocr` -> an embedding -> `vector.upsert` and `vector.query`. Infrai uses one key and one base URL for both parts of this pipeline: the OCR REST calls use `https://api.infrai.cc/v1`, and the OpenAI-compatible embeddings client uses that same base URL. There is no second service credential to thread through the workflow.

## The decision in code

The repository treats the PDF as the source record. OCR happens once, then the exact extracted text is embedded and indexed with metadata for `order_id`, `seller_id`, and `buyer_id`. A small domain function maps familiar scan language to a buyer update:

| Extracted wording | Update |
| --- | --- |
| `shipped` or `dispatch` | `handed_to_carrier` |
| `packed` or `ready` | `packed` |
| anything else | `needs_review` |

This is the architecture decision record in executable form. A local OCR binary would add installation and document-specific tuning to the service. A document extraction vendor plus a separate search vendor would split the request boundary and credentials. The selected pipeline keeps the content workflow visible: one scan, one text value, one vector record, and a buyer state that can be inspected in a test.

The practical gotcha is that a vector query takes the embedding itself, not the original question. `process_order` computes it before calling `vector.query`; the API receives `embedding`, `top_k`, and `include_metadata`.

## Run the sample

Create the vector collection in your Infrai account with the dimension used by your embedding model, then export these values:

```bash
export INFRAI_API_KEY="your-key"
export INFRAI_COLLECTION="marketplace-orders"
export ORDER_ID="order-1042"
export SELLER_ID="seller-7"
export BUYER_ID="buyer-19"
export ORDER_PDF="base64-or-supported-pdf-value"
python3 -m src.order_document
```

The command prints the order id, the buyer update, the OCR text, and nearby vector matches. `ORDER_PDF` is the value accepted by the PDF OCR request; the example intentionally leaves document transport outside the domain workflow.

## Verify the business rule

The focused test input is a dispatch sentence. Its expected result is `handed_to_carrier`, while an unclassified invoice scan remains `needs_review`.

```bash
python3 -m pytest tests/test_order_document.py
```

The tests do not contact the service. They pin the decision that a content or media application displays to a buyer after the scan has been read.

## Files

`src/order_document.py` contains the typed domain input, envelope-aware HTTP boundary, OCR-to-vector workflow, and runnable entry point. `tests/test_order_document.py` covers the observable buyer update decision. `requirements.txt` is the only runtime dependency because embeddings use the official OpenAI client with an Infrai-compatible base URL.

## Architecture record

The chosen option is a Python service with typed request data and a focused route-shaped workflow. It favors a short, inspectable path over a general document framework. It also gives the search index the same text that the buyer-support view can quote, which keeps retrieval results connected to the original marketplace document.

## Production notes: Marketplace Order Ocr Search

Above is the happy path. The production checklist: The details below apply to Marketplace Order Ocr Search.

**Account & key**

**Marketplace Order Ocr Search:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Marketplace Order Ocr Search: PDF**
- **Marketplace Order Ocr Search:** Generation draws on credit; large/complex documents cost more — watch `GET /v1/account/usage`.
