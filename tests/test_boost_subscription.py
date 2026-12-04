"""
Tests for Priority Placement (â‚¹49) Subscription Feature:
- Access control and ownership verification for boost subscription
- â‚¹49 (4900 paise) subscription record creation and status updates
- Listing ranking priority (boosted listing ranks #1 at top of catalog)
- Admin dashboard subscription metrics
"""
import io
import uuid
from backend.models import Listing, ListingSubscription, Payment, Notification, AuditEvent
from backend.database import db
from backend.services.listing_service import query_catalog


def test_boost_page_access_control(client, seller_user, other_seller_user, approved_listing):
    # Unauthenticated visitor redirected to login
    response = client.get(f"/seller/boost/{approved_listing.id}")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    # Other seller receives 403 Forbidden
    with client.session_transaction() as sess:
        sess["user_id"] = other_seller_user.id
        sess["user_name"] = other_seller_user.name
        sess["user_email"] = other_seller_user.email

    response = client.get(f"/seller/boost/{approved_listing.id}")
    assert response.status_code == 403

    # Legitimate owner receives 200 OK with â‚¹49 subscription information
    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    response = client.get(f"/seller/boost/{approved_listing.id}")
    assert response.status_code == 200
    assert b"Priority Placement" in response.data
    assert b"49" in response.data


def test_boost_creates_pending_manual_upi_payment(client, seller_user, approved_listing):
    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    assert not approved_listing.is_featured
    assert not approved_listing.is_priority

    response = client.post(
        f"/seller/boost/{approved_listing.id}/create-order",
        follow_redirects=True
    )
    assert response.status_code == 200

    subscription = ListingSubscription.query.filter_by(
        listing_id=approved_listing.id,
        seller_id=seller_user.id,
        status="pending",
        payment_status="pending"
    ).first()
    assert subscription is not None
    assert subscription.amount_paise == 4900
    assert subscription.payment_method == "upi_manual"

    payment = Payment.query.filter_by(
        subscription_id=subscription.id,
        user_id=seller_user.id,
        provider="upi_manual",
        purpose="priority_boost"
    ).first()
    assert payment is not None
    assert payment.amount_paise == 4900
    assert payment.status == "pending"

    db.session.refresh(approved_listing)
    assert approved_listing.is_featured is False
    assert approved_listing.is_priority is False

def test_boost_page_shows_active_when_already_boosted(client, seller_user, approved_listing):
    approved_listing.is_featured = True
    db.session.commit()

    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    response = client.get(f"/seller/boost/{approved_listing.id}")
    assert response.status_code == 200
    assert b"Priority Placement is Active" in response.data


def test_boosted_listing_ranks_first_in_catalog(app, seller_user):
    # Create non-boosted listing
    regular_listing = Listing(
        id=str(uuid.uuid4()),
        seller_id=seller_user.id,
        brand="Apple",
        model="iPhone 13",
        price_paise=3500000,
        storage="128GB",
        condition="Good",
        description="Regular listing",
        approval_status="approved",
        inventory_status="available",
        is_featured=False
    )
    db.session.add(regular_listing)

    # Create boosted listing (Sell First subscription)
    boosted_listing = Listing(
        id=str(uuid.uuid4()),
        seller_id=seller_user.id,
        brand="Apple",
        model="iPhone 14",
        price_paise=4500000,
        storage="128GB",
        condition="Like New",
        description="Boosted priority listing",
        approval_status="approved",
        inventory_status="available",
        is_featured=True
    )
    db.session.add(boosted_listing)
    db.session.commit()

    # Query catalog
    catalog = query_catalog(brand="Apple", sort_by="latest")
    items = catalog.items

    # Boosted phone must appear first in catalog
    assert len(items) >= 2
    assert items[0].id == boosted_listing.id
    assert items[0].is_priority is True


def test_admin_dashboard_metrics_for_boosts(client, admin_user, seller_user, approved_listing):
    # Create verified paid subscription
    sub = ListingSubscription(
        id=str(uuid.uuid4()),
        listing_id=approved_listing.id,
        seller_id=seller_user.id,
        plan_name="Priority Placement (Sell First)",
        amount_paise=4900,
        status="active",
        payment_status="paid"
    )
    approved_listing.is_featured = True
    db.session.add(sub)
    db.session.commit()

    # Admin session
    with client.session_transaction() as sess:
        sess["user_id"] = admin_user.id
        sess["user_name"] = admin_user.name
        sess["user_email"] = admin_user.email
        sess["admin_authenticated"] = True

    response = client.get("/admin")
    assert response.status_code == 200
    assert b"Priority Boosts (&#8377;49)" in response.data or b"Priority Boosts" in response.data
    assert b"Boost Revenue" in response.data
    assert b"49" in response.data


def _create_test_image():
    return (io.BytesIO(b"\xff\xd8\xff\xe0" + b"\x00" * 30), "phone.jpg")


def test_sell_page_renders_listing_type_cards(client, seller_user):
    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    response = client.get("/sell")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Choose Listing Type" in html
    assert "Free Listing" in html
    assert "Priority Listing" in html
    assert "Post your phone on iSellora without any listing fee." in html
    assert "Give your phone greater visibility with priority placement after approval." in html
    assert "&#8377;0" in html
    assert "&#8377;49" in html


def test_submit_free_listing_workflow(client, seller_user):
    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    img_stream, img_name = _create_test_image()
    response = client.post("/sell", data={
        "brand": "OnePlus",
        "model": "11R 5G",
        "price": "28000",
        "storage": "128GB",
        "description": "Clean OnePlus 11R.",
        "listing_type": "free",
        "photos": [(img_stream, img_name)]
    }, content_type="multipart/form-data")

    # Should redirect to seller dashboard
    assert response.status_code == 302
    assert "/seller/listings" in response.headers["Location"] or "/seller-dashboard" in response.headers["Location"]

    listing = Listing.query.filter_by(seller_id=seller_user.id, model="11R 5G").first()
    assert listing is not None
    assert listing.approval_status == "pending"
    assert listing.is_featured is False
    assert listing.is_priority is False


def test_submit_priority_listing_redirects_to_boost_checkout(client, seller_user):
    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    img_stream, img_name = _create_test_image()
    response = client.post("/sell", data={
        "brand": "Google",
        "model": "Pixel 8 Pro",
        "price": "62000",
        "storage": "256GB",
        "description": "Mint condition Pixel 8 Pro.",
        "listing_type": "priority",
        "photos": [(img_stream, img_name)]
    }, content_type="multipart/form-data")

    # Priority listing submission redirects to the manual payment boost page
    assert response.status_code == 302
    assert "/seller/boost/" in response.headers["Location"]

    listing = Listing.query.filter_by(seller_id=seller_user.id, model="Pixel 8 Pro").first()
    assert listing is not None
    assert listing.approval_status == "pending"
    # Even though priority was selected, priority boost is NOT active until payment is completed!
    assert listing.is_featured is False
    assert listing.is_priority is False


def test_homepage_hero_renders_clean_theme_and_actions(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Smartphones You Can" in html
    assert "Trust" in html
    assert "Deserve" in html
    assert "Explore Phones" in html
    assert "Sell Your Phone" in html
    assert "Find your upgrade" in html
    assert "Your next phone" in html

def _create_pending_boost_payment(app, seller_user, listing):
    """Create a pending manual-UPI boost subscription and payment."""
    subscription = ListingSubscription(
        listing_id=listing.id,
        seller_id=seller_user.id,
        plan_name="Priority Placement (Sell First)",
        amount_paise=4900,
        status="pending",
        payment_method="upi_manual",
        payment_status="pending"
    )
    db.session.add(subscription)
    db.session.flush()

    payment = Payment(
        subscription_id=subscription.id,
        user_id=seller_user.id,
        purpose="priority_boost",
        provider="upi_manual",
        upi_reference="BOOSTUTR12345678",
        amount_paise=4900,
        currency="INR",
        status="pending"
    )
    db.session.add(payment)
    db.session.commit()
    return subscription, payment


def _set_admin_session(client, admin_user):
    with client.session_transaction() as sess:
        sess["user_id"] = admin_user.id
        sess["user_name"] = admin_user.name
        sess["user_email"] = admin_user.email
        sess["admin_authenticated"] = True


def test_admin_verifies_boost_payment_and_activates_subscription(
    app, client, admin_user, seller_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        app, seller_user, approved_listing
    )
    _set_admin_session(client, admin_user)

    response = client.post(
        f"/admin/payment/{payment.id}/boost/verify",
        follow_redirects=False
    )

    assert response.status_code == 302
    db.session.refresh(payment)
    db.session.refresh(subscription)
    db.session.refresh(approved_listing)

    assert payment.status == "paid"
    assert payment.reviewed_by == admin_user.id
    assert payment.paid_at is not None
    assert subscription.status == "active"
    assert subscription.payment_status == "paid"
    assert subscription.expires_at is not None
    assert approved_listing.is_featured is True


def test_non_admin_cannot_verify_boost_payment(
    app, client, seller_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        app, seller_user, approved_listing
    )
    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    response = client.post(f"/admin/payment/{payment.id}/boost/verify")

    assert response.status_code == 403
    db.session.refresh(payment)
    db.session.refresh(subscription)
    assert payment.status == "pending"
    assert subscription.payment_status == "pending"


def test_admin_rejects_boost_payment(
    app, client, admin_user, seller_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        app, seller_user, approved_listing
    )
    _set_admin_session(client, admin_user)

    response = client.post(
        f"/admin/payment/{payment.id}/boost/reject",
        data={"reason": "UPI payment could not be verified"},
        follow_redirects=False
    )

    assert response.status_code == 302
    db.session.refresh(payment)
    db.session.refresh(subscription)
    assert payment.status == "failed"
    assert payment.error_code == "BOOST_UPI_REFERENCE_REJECTED"
    assert subscription.status == "failed"
    assert subscription.payment_status == "failed"
    assert approved_listing.is_featured is False


def test_rejected_boost_payment_can_be_retried_with_new_payment(
    app, client, admin_user, seller_user, approved_listing
):
    subscription, old_payment = _create_pending_boost_payment(
        app, seller_user, approved_listing
    )
    _set_admin_session(client, admin_user)

    client.post(
        f"/admin/payment/{old_payment.id}/boost/reject",
        data={"reason": "Reference not found"}
    )

    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email
        sess.pop("admin_authenticated", None)

    response = client.post(
        f"/seller/boost/{approved_listing.id}/create-order",
        follow_redirects=False
    )

    assert response.status_code == 302
    db.session.refresh(subscription)
    assert subscription.status == "failed"
    assert subscription.payment_status == "failed"

    subscriptions = ListingSubscription.query.filter_by(
        listing_id=approved_listing.id,
        seller_id=seller_user.id
    ).order_by(ListingSubscription.created_at.asc()).all()

    assert len(subscriptions) == 2
    new_subscription = subscriptions[-1]
    assert new_subscription.id != subscription.id
    assert new_subscription.status == "pending"
    assert new_subscription.payment_status == "pending"

    new_payment = Payment.query.filter_by(
        subscription_id=new_subscription.id,
        user_id=seller_user.id,
        provider="upi_manual",
        purpose="priority_boost"
    ).one()

    assert new_payment.status == "pending"
    assert new_payment.upi_reference is None


def test_duplicate_boost_utr_is_rejected(
    app, client, seller_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        app, seller_user, approved_listing
    )
    payment.upi_reference = None
    db.session.commit()

    another_listing = Listing(
        id=str(uuid.uuid4()),
        seller_id=seller_user.id,
        brand="Samsung",
        model="Galaxy S24",
        price_paise=5000000,
        storage="128GB",
        battery_health=95,
        condition="Like New",
        description="Test listing",
        approval_status="approved",
        inventory_status="available",
        seller_name=seller_user.name,
        seller_phone=seller_user.phone
    )
    db.session.add(another_listing)
    db.session.flush()

    other_subscription = ListingSubscription(
        listing_id=another_listing.id,
        seller_id=seller_user.id,
        amount_paise=4900,
        status="pending",
        payment_method="upi_manual",
        payment_status="pending"
    )
    db.session.add(other_subscription)
    db.session.flush()

    other_payment = Payment(
        subscription_id=other_subscription.id,
        user_id=seller_user.id,
        purpose="priority_boost",
        provider="upi_manual",
        upi_reference="DUPLICATE123456",
        amount_paise=4900,
        currency="INR",
        status="pending"
    )
    db.session.add(other_payment)
    db.session.commit()

    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    response = client.post(
        f"/seller/boost/{approved_listing.id}/upi-reference",
        data={"upi_reference": "DUPLICATE123456"},
        follow_redirects=True
    )

    assert response.status_code == 200
    db.session.refresh(payment)
    assert payment.upi_reference is None


def test_boost_utr_submission_normalizes_spaces(
    app, client, seller_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        app, seller_user, approved_listing
    )
    payment.upi_reference = None
    db.session.commit()

    with client.session_transaction() as sess:
        sess["user_id"] = seller_user.id
        sess["user_name"] = seller_user.name
        sess["user_email"] = seller_user.email

    response = client.post(
        f"/seller/boost/{approved_listing.id}/upi-reference",
        data={"upi_reference": "  BOOST 12345678  "},
        follow_redirects=True
    )

    assert response.status_code == 200
    db.session.refresh(payment)
    assert payment.upi_reference == "BOOST12345678"
    assert payment.upi_submitted_at is not None

# Additional tests for Manual UPI Priority Boost payments

def _login_boost_test_user(client, user, admin=False):
    with client.session_transaction() as sess:
        sess["user_id"] = user.id
        sess["user_name"] = user.name
        sess["user_email"] = user.email
        if admin:
            sess["admin_authenticated"] = True


def _create_pending_boost_payment(seller_user, listing=None, upi_reference=None):
    # Support both legacy calls: (app, seller, listing)
    # and current calls: (seller, listing, optional_utr).
    if hasattr(seller_user, "app_context"):
        seller_user, listing, upi_reference = listing, upi_reference, "BOOSTUTR12345678"

    subscription = ListingSubscription(
        listing_id=listing.id,
        seller_id=seller_user.id,
        plan_name="Priority Placement (Sell First)",
        amount_paise=4900,
        status="pending",
        payment_method="upi_manual",
        payment_status="pending",
    )
    db.session.add(subscription)
    db.session.flush()

    payment = Payment(
        subscription_id=subscription.id,
        user_id=seller_user.id,
        purpose="priority_boost",
        provider="upi_manual",
        amount_paise=4900,
        currency="INR",
        status="pending",
        upi_reference=upi_reference,
    )
    db.session.add(payment)
    db.session.commit()
    return subscription, payment


def test_admin_can_verify_boost_upi_payment_and_activate_subscription(
    client, seller_user, admin_user, approved_listing
):
    from datetime import timedelta
    from backend.models import utc_now

    subscription, payment = _create_pending_boost_payment(
        seller_user, approved_listing, "BOOSTUTR12345678"
    )
    _login_boost_test_user(client, admin_user, admin=True)
    before = utc_now()

    response = client.post(
        f"/admin/payment/{payment.id}/boost/verify",
        follow_redirects=True,
    )

    db.session.refresh(payment)
    db.session.refresh(subscription)
    db.session.refresh(approved_listing)

    assert response.status_code == 200
    assert payment.status == "paid"
    assert subscription.status == "active"
    assert subscription.payment_status == "paid"
    assert subscription.expires_at is not None
    expiry_time = subscription.expires_at.replace(tzinfo=before.tzinfo)
    assert timedelta(days=29) < expiry_time - before <= timedelta(days=30, seconds=5)
    assert approved_listing.is_featured is True


def test_non_admin_cannot_verify_boost_payment(
    client, seller_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        seller_user, approved_listing, "BOOSTUTR22345678"
    )
    _login_boost_test_user(client, seller_user)

    response = client.post(
        f"/admin/payment/{payment.id}/boost/verify",
        follow_redirects=False,
    )

    db.session.refresh(payment)
    db.session.refresh(subscription)
    assert response.status_code == 403
    assert payment.status == "pending"
    assert subscription.status == "pending"


def test_admin_can_reject_boost_upi_payment(
    client, seller_user, admin_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        seller_user, approved_listing, "BOOSTUTR32345678"
    )
    _login_boost_test_user(client, admin_user, admin=True)

    response = client.post(
        f"/admin/payment/{payment.id}/boost/reject",
        data={"reason": "UTR does not match the bank statement"},
        follow_redirects=True,
    )

    db.session.refresh(payment)
    db.session.refresh(subscription)
    assert response.status_code == 200
    assert payment.status == "failed"
    assert payment.error_code == "BOOST_UPI_REFERENCE_REJECTED"
    assert "does not match" in payment.error_description
    assert subscription.status == "failed"
    assert subscription.payment_status == "failed"


def test_rejected_boost_payment_can_be_retried_with_new_payment(
    client, seller_user, admin_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        seller_user, approved_listing, "BOOSTUTR42345678"
    )
    _login_boost_test_user(client, admin_user, admin=True)

    reject_response = client.post(
        f"/admin/payment/{payment.id}/boost/reject",
        data={"reason": "Incorrect UTR"},
        follow_redirects=True,
    )
    assert reject_response.status_code == 200

    _login_boost_test_user(client, seller_user)
    retry_response = client.post(
        f"/seller/boost/{approved_listing.id}/create-order",
        follow_redirects=True,
    )

    subscriptions = ListingSubscription.query.filter_by(
        listing_id=approved_listing.id,
        seller_id=seller_user.id,
    ).order_by(ListingSubscription.created_at.desc()).all()

    assert retry_response.status_code == 200
    assert len(subscriptions) >= 2
    new_subscription = subscriptions[0]
    assert new_subscription.id != subscription.id
    assert new_subscription.status == "pending"
    assert new_subscription.payment_status == "pending"

    new_payment = Payment.query.filter_by(
        subscription_id=new_subscription.id,
        purpose="priority_boost",
        provider="upi_manual",
    ).first()
    assert new_payment is not None
    assert new_payment.status == "pending"
    assert new_payment.upi_reference is None


def test_duplicate_upi_reference_is_rejected_for_boost(
    client, seller_user, approved_listing
):
    duplicate_reference = "DUPLICATEUTR1234"

    existing_payment = Payment(
        user_id=seller_user.id,
        purpose="order",
        provider="upi_manual",
        amount_paise=100,
        currency="INR",
        status="pending",
        upi_reference=duplicate_reference,
    )
    db.session.add(existing_payment)
    db.session.commit()

    subscription, payment = _create_pending_boost_payment(
        seller_user, approved_listing
    )
    _login_boost_test_user(client, seller_user)

    response = client.post(
        f"/seller/boost/{approved_listing.id}/upi-reference",
        data={"upi_reference": duplicate_reference},
        follow_redirects=True,
    )

    db.session.refresh(payment)
    assert response.status_code == 200
    assert payment.upi_reference is None
    assert payment.status == "pending"


def test_boost_utr_is_normalized_and_invalid_reference_is_rejected(
    client, seller_user, approved_listing
):
    subscription, payment = _create_pending_boost_payment(
        seller_user, approved_listing
    )
    _login_boost_test_user(client, seller_user)

    invalid_response = client.post(
        f"/seller/boost/{approved_listing.id}/upi-reference",
        data={"upi_reference": "123"},
        follow_redirects=True,
    )
    db.session.refresh(payment)
    assert invalid_response.status_code == 200
    assert payment.upi_reference is None

    valid_response = client.post(
        f"/seller/boost/{approved_listing.id}/upi-reference",
        data={"upi_reference": "ABCD 1234"},
        follow_redirects=True,
    )
    db.session.refresh(payment)
    assert valid_response.status_code == 200
    assert payment.upi_reference == "ABCD1234"
