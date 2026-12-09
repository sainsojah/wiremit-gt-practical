"""API behaviour from the brief: create, read, cancel, list, and invalid input."""

from __future__ import annotations

import json

import psycopg


def post_transfer(client, customer_id=1, recipient_id=1, amount="100.00"):
    if isinstance(amount, str):
        amount_json = json.dumps(amount)
    else:
        amount_json = str(amount)
    body = (
        f'{{"customerId": {customer_id}, "recipientId": {recipient_id}, '
        f'"amount": {amount_json}}}'
    )
    return client.post(
        "/transfers",
        content=body,
        headers={"Content-Type": "application/json"},
    )


def test_health(client) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_health_when_the_database_cannot_be_reached(client, monkeypatch) -> None:
    def fail(*_args, **_kwargs):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr("app.main.connect", fail)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "detail": "database unreachable"}


def test_fee_quote_uses_calculate_fee_and_saves_nothing(client, connection) -> None:
    before = connection.execute("SELECT COUNT(*) AS total FROM transfers").fetchone()["total"]
    hundred = client.get("/fees", params={"amount": "100.00"})
    half_up = client.get("/fees", params={"amount": "67.50"})
    assert hundred.status_code == 200
    assert hundred.json() == {"amount": "100.00", "fee": "3.00", "total": "103.00"}
    assert half_up.status_code == 200
    assert half_up.json() == {"amount": "67.50", "fee": "2.03", "total": "69.53"}
    after = connection.execute("SELECT COUNT(*) AS total FROM transfers").fetchone()["total"]
    assert after == before


def test_fee_quote_rejects_an_amount_outside_the_range(client) -> None:
    response = client.get("/fees", params={"amount": "5"})
    assert response.status_code == 400
    assert response.json()["detail"] == "amount must be between 10.00 and 1000.00 USD"


def test_home_page_is_served(client) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "Wiremit" in response.text


def test_create_uses_the_fee_rules(client) -> None:
    # Strings and JSON numbers both have to survive. 66.67 is the awkward 3% case.
    cases = [
        ("10.00", "10.00", "2.00", "12.00"),
        ("50.00", "50.00", "2.00", "52.00"),
        (66.67, "66.67", "2.00", "68.67"),
        ("100.00", "100.00", "3.00", "103.00"),
        ("67.50", "67.50", "2.03", "69.53"),
        (1000, "1000.00", "30.00", "1030.00"),
    ]
    for amount, shown, fee, total in cases:
        response = post_transfer(client, amount=amount)
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["amount"] == shown
        assert body["fee"] == fee
        assert body["total"] == total
        assert body["status"] == "PENDING"
        assert body["customerId"] == 1
        assert body["recipientId"] == 1


def test_invalid_amounts_are_400(client) -> None:
    for amount in ["9.99", "1000.01", "0", "10.001", "abc", "-5"]:
        response = post_transfer(client, amount=amount)
        assert response.status_code == 400, amount
        assert "detail" in response.json()


def test_amount_below_the_minimum_names_the_range(client) -> None:
    response = post_transfer(client, amount="9.99")
    assert response.json()["detail"] == "amount must be between 10.00 and 1000.00 USD"


def test_missing_amount_is_400(client) -> None:
    response = client.post(
        "/transfers",
        content='{"customerId": 1, "recipientId": 1}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "amount is required"


def test_empty_body_is_400(client) -> None:
    response = client.post("/transfers", content="", headers={"Content-Type": "application/json"})
    assert response.status_code == 400


def test_unknown_customer_on_create_is_400(client) -> None:
    response = post_transfer(client, customer_id=99)
    assert response.status_code == 400
    assert response.json()["detail"] == "Customer not found"


def test_recipient_must_belong_to_the_customer(client, api_data) -> None:
    before = api_data.execute("SELECT COUNT(*) AS n FROM transfers").fetchone()["n"]
    response = post_transfer(client, customer_id=1, recipient_id=2, amount="100.00")
    after = api_data.execute("SELECT COUNT(*) AS n FROM transfers").fetchone()["n"]
    assert response.status_code == 400
    assert response.json()["detail"] == "Recipient does not belong to this customer"
    assert after == before


def test_get_missing_transfer_is_404(client) -> None:
    response = client.get("/transfers/999")
    assert response.status_code == 404
    assert response.json()["detail"] == "Transfer not found"


def test_get_returns_the_created_transfer(client) -> None:
    created = post_transfer(client, amount="100.00")
    transfer_id = created.json()["id"]
    fetched = client.get(f"/transfers/{transfer_id}")
    assert fetched.status_code == 200
    assert fetched.json() == created.json()


def test_cancel_pending_then_a_second_cancel_is_409(client) -> None:
    created = post_transfer(client, amount="80.00")
    transfer_id = created.json()["id"]

    cancelled = client.patch(f"/transfers/{transfer_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["fee"] == "2.40"

    again = client.patch(f"/transfers/{transfer_id}/cancel")
    assert again.status_code == 409
    assert "PENDING" in again.json()["detail"]
    assert client.get(f"/transfers/{transfer_id}").json()["status"] == "CANCELLED"


def test_cannot_cancel_a_paid_transfer(client, api_data) -> None:
    created = post_transfer(client, amount="100.00")
    transfer_id = created.json()["id"]
    api_data.execute(
        "UPDATE transfers SET status = 'PAID' WHERE id = %s",
        (transfer_id,),
    )
    response = client.patch(f"/transfers/{transfer_id}/cancel")
    assert response.status_code == 409
    assert "PAID" in response.json()["detail"]


def test_cancel_missing_transfer_is_404(client) -> None:
    response = client.patch("/transfers/999/cancel")
    assert response.status_code == 404


def test_list_is_newest_first_and_can_filter_by_status(client) -> None:
    older = post_transfer(client, amount="100.00").json()
    newer = post_transfer(client, amount="50.00").json()
    client.patch(f"/transfers/{older['id']}/cancel")

    listed = client.get("/customers/1/transfers")
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [newer["id"], older["id"]]

    pending = client.get("/customers/1/transfers", params={"status": "pending"})
    assert [row["id"] for row in pending.json()] == [newer["id"]]

    cancelled = client.get("/customers/1/transfers", params={"status": "CANCELLED"})
    assert [row["id"] for row in cancelled.json()] == [older["id"]]


def test_list_rejects_an_unknown_status_instead_of_interpolating_it(client) -> None:
    response = client.get(
        "/customers/1/transfers",
        params={"status": "PENDING' OR '1'='1"},
    )
    assert response.status_code == 400
    assert "PENDING" in response.json()["detail"]


def test_list_for_an_unknown_customer_is_404(client) -> None:
    response = client.get("/customers/42/transfers")
    assert response.status_code == 404
    assert response.json()["detail"] == "Customer not found"


def test_customer_with_no_transfers_gets_an_empty_list(client) -> None:
    response = client.get("/customers/2/transfers")
    assert response.status_code == 200
    assert response.json() == []


def test_a_bad_path_id_is_400(client) -> None:
    response = client.get("/transfers/not-a-number")
    assert response.status_code == 400
