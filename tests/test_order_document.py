from src.order_document import buyer_update


def test_scanned_dispatch_notice_becomes_handoff_update():
    text = "Marketplace order 1042 was packed and shipped to the carrier."
    assert buyer_update(text) == "handed_to_carrier"


def test_unclassified_scan_stays_with_review_queue():
    assert buyer_update("Invoice image contains a partial address.") == "needs_review"
