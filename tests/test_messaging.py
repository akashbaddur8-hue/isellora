from backend.database import db
from backend.models import Conversation, ChatMessage, Listing


def login_as(client, user):
    with client.session_transaction() as sess:
        sess["user_id"] = user.id
        sess["user_name"] = user.name
        sess["user_email"] = user.email


def start_conversation(client, listing):
    return client.post(
        f"/messages/start/{listing.id}",
        data={"body": "Hello, is this phone available?"},
        follow_redirects=False
    )


def test_guest_cannot_access_inbox(client):
    response = client.get("/messages", follow_redirects=False)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_buyer_can_start_conversation(client, buyer_user, approved_listing):
    login_as(client, buyer_user)

    response = start_conversation(client, approved_listing)

    assert response.status_code == 302
    assert "/messages/" in response.headers["Location"]
    assert Conversation.query.count() == 1
    assert ChatMessage.query.count() == 1


def test_seller_can_view_and_reply(client, buyer_user, seller_user, approved_listing):
    login_as(client, buyer_user)
    response = start_conversation(client, approved_listing)
    conversation_url = response.headers["Location"]

    login_as(client, seller_user)
    view_response = client.get(conversation_url)
    assert view_response.status_code == 200

    conversation = Conversation.query.first()
    reply_response = client.post(
        f"/messages/{conversation.id}/send",
        data={"body": "Yes, the phone is available."},
        follow_redirects=False
    )

    assert reply_response.status_code == 302
    assert ChatMessage.query.count() == 2


def test_third_user_cannot_view_or_send_message(
    client, buyer_user, approved_listing, other_seller_user
):
    login_as(client, buyer_user)
    response = start_conversation(client, approved_listing)
    conversation = Conversation.query.first()

    login_as(client, other_seller_user)

    view_response = client.get(f"/messages/{conversation.id}")
    assert view_response.status_code == 404

    send_response = client.post(
        f"/messages/{conversation.id}/send",
        data={"body": "Unauthorized message"}
    )
    assert send_response.status_code == 404
    assert ChatMessage.query.count() == 1


def test_seller_cannot_start_conversation_with_own_listing(
    client, seller_user, approved_listing
):
    login_as(client, seller_user)

    response = start_conversation(client, approved_listing)

    assert response.status_code == 403
    assert Conversation.query.count() == 0


def test_duplicate_start_reuses_same_conversation(
    client, buyer_user, approved_listing
):
    login_as(client, buyer_user)

    first = start_conversation(client, approved_listing)
    second = start_conversation(client, approved_listing)

    assert first.status_code == 302
    assert second.status_code == 302
    assert Conversation.query.count() == 1
    assert ChatMessage.query.count() == 2


def test_cannot_start_new_conversation_for_unavailable_listing(
    client, buyer_user, approved_listing
):
    login_as(client, buyer_user)
    approved_listing.inventory_status = "sold"
    db.session.commit()

    response = start_conversation(client, approved_listing)

    assert response.status_code == 400
    assert Conversation.query.count() == 0


def test_existing_conversation_remains_accessible_after_listing_sold(
    client, buyer_user, approved_listing
):
    login_as(client, buyer_user)
    start_conversation(client, approved_listing)
    conversation = Conversation.query.first()

    approved_listing.inventory_status = "sold"
    db.session.commit()

    response = client.get(f"/messages/{conversation.id}")
    assert response.status_code == 200


def test_blank_message_is_rejected(client, buyer_user, approved_listing):
    login_as(client, buyer_user)
    start_conversation(client, approved_listing)
    conversation = Conversation.query.first()

    response = client.post(
        f"/messages/{conversation.id}/send",
        data={"body": "   "}
    )

    assert response.status_code == 400
    assert ChatMessage.query.count() == 1


def test_message_over_2000_characters_is_rejected(
    client, buyer_user, approved_listing
):
    login_as(client, buyer_user)
    start_conversation(client, approved_listing)
    conversation = Conversation.query.first()

    response = client.post(
        f"/messages/{conversation.id}/send",
        data={"body": "x" * 2001}
    )

    assert response.status_code == 400
    assert ChatMessage.query.count() == 1


def test_guest_cannot_send_message(client):
    response = client.post(
        "/messages/invalid-id/send",
        data={"body": "Hello"}
    )
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
def test_unread_message_is_marked_read_when_seller_opens_chat(
    client, buyer_user, seller_user, approved_listing
):
    login_as(client, buyer_user)
    start_conversation(client, approved_listing)

    conversation = Conversation.query.first()
    message = ChatMessage.query.first()

    assert message.is_read is False

    login_as(client, seller_user)
    response = client.get(f"/messages/{conversation.id}")

    assert response.status_code == 200

    db.session.refresh(message)
    assert message.is_read is True


def test_buyer_does_not_see_own_message_as_unread(
    client, buyer_user, approved_listing
):
    login_as(client, buyer_user)
    start_conversation(client, approved_listing)

    conversation = Conversation.query.first()
    message = ChatMessage.query.first()

    assert message.sender_id == buyer_user.id
    assert message.is_read is False

    response = client.get(f"/messages/{conversation.id}")

    assert response.status_code == 200

    db.session.refresh(message)
    assert message.is_read is False

from urllib.parse import parse_qs, urlparse


def get_login_next(response):
    return parse_qs(urlparse(response.headers["Location"]).query).get("next", [None])[0]


def test_guest_redirects_preserve_messaging_destination_inbox(client):
    response = client.get("/messages", follow_redirects=False)
    assert response.status_code == 302
    assert get_login_next(response) == "/messages"


def test_guest_redirects_to_same_listing_after_message_seller(client, approved_listing):
    response = client.post(
        f"/messages/start/{approved_listing.id}",
        data={"body": "Hello"},
        follow_redirects=False
    )
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert get_login_next(response) == f"/products/{approved_listing.id}"


def test_guest_conversation_view_redirects_to_inbox(client, buyer_user, approved_listing):
    login_as(client, buyer_user)
    start_conversation(client, approved_listing)

    conversation = Conversation.query.first()
    with client.session_transaction() as sess:
        sess.clear()

    response = client.get(f"/messages/{conversation.id}", follow_redirects=False)
    assert response.status_code == 302
    assert get_login_next(response) == "/messages"


def test_guest_send_redirects_to_inbox(client, buyer_user, approved_listing):
    login_as(client, buyer_user)
    start_conversation(client, approved_listing)

    conversation = Conversation.query.first()
    with client.session_transaction() as sess:
        sess.clear()

    response = client.post(
        f"/messages/{conversation.id}/send",
        data={"body": "Hello"},
        follow_redirects=False
    )
    assert response.status_code == 302
    assert get_login_next(response) == "/messages"
