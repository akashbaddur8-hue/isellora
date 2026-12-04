from datetime import timedelta

from backend.models import Listing, Order, Payment, utc_now
from backend.database import db
from backend.services.order_service import create_order, record_cod_payment_collection
from backend.services.inventory_service import expire_abandoned_reservations


def test_cod_order_workflow_independent_of_gateway(app, buyer_user, approved_listing):
    with app.app_context():
        order, err = create_order(
            buyer_id=buyer_user.id,
            listing_id=approved_listing.id,
            buyer_name=buyer_user.name,
            buyer_phone=buyer_user.phone,
            delivery_method="shipping",
            shipping_address="789 Lane, Pune",
            pincode="411001",
            payment_method="cod"
        )
        assert err == ""
        assert order.status == "Pending"
        assert order.payment_method == "cod"
        assert order.payment_status == "Not collected"
        assert Payment.query.filter_by(order_id=order.id).first() is None


def test_cod_payment_collection_requires_delivered_state(app, buyer_user, seller_user, approved_listing):
    with app.app_context():
        order, err = create_order(
            buyer_id=buyer_user.id,
            listing_id=approved_listing.id,
            buyer_name=buyer_user.name,
            buyer_phone=buyer_user.phone,
            delivery_method="pickup",
            shipping_address="Local Pickup",
            payment_method="cod"
        )
        assert err == ""

        ok, err = record_cod_payment_collection(
            order, actor_id=seller_user.id, actor_role="seller"
        )
        assert not ok
        assert "delivered" in err.lower()

        order.status = "Delivered"
        db.session.commit()

        ok, msg = record_cod_payment_collection(
            order, actor_id=seller_user.id, actor_role="seller"
        )
        assert ok
        assert order.payment_status == "Collected upon delivery"


def test_abandoned_upi_reservation_expiry_frees_inventory(app, buyer_user, approved_listing):
    with app.app_context():
        order, err = create_order(
            buyer_id=buyer_user.id,
            listing_id=approved_listing.id,
            buyer_name=buyer_user.name,
            buyer_phone=buyer_user.phone,
            delivery_method="pickup",
            shipping_address="Local Pickup",
            payment_method="upi"
        )
        assert err == ""
        assert order.payment_status == "pending"

        db.session.expire_all()
        fresh_listing = db.session.get(Listing, approved_listing.id)
        assert fresh_listing.inventory_status == "reserved"

        order.created_at = utc_now() - timedelta(minutes=45)
        db.session.commit()

        released_count = expire_abandoned_reservations(timeout_minutes=30)
        assert released_count >= 1

        db.session.expire_all()
        fresh_listing = db.session.get(Listing, approved_listing.id)
        fresh_order = db.session.get(Order, order.id)

        assert fresh_listing.inventory_status == "available"
        assert fresh_order.status == "Cancelled"
        assert fresh_order.cancelled_by == "system"
