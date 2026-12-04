## 2. Manual Payment Architecture (UPI & COD)

iSellora supports two payment methods: **Manual UPI Payment** and **Cash on Delivery (COD)**. Razorpay and other automated payment gateway integrations are not used.

- **Manual UPI Payments**:
  - Buyers place an order and complete payment by scanning the UPI QR code displayed by iSellora.
  - Buyers submit their UPI Transaction Reference (UTR) from the Orders page.
  - UTR submissions are validated and duplicate references are rejected.
  - Payments remain pending until an authorized administrator independently verifies the transaction.
  - Administrators can verify or reject submitted UPI references. Verification and rejection are recorded in audit events, with relevant notifications.
  - Failed UPI submissions can be retried using a new UTR.

- **Cash on Delivery (COD)**:
  - Buyers can place orders using COD without making an online payment.
  - COD payment status remains `Not collected` until payment is collected upon delivery.
  - Authorized post-delivery collection is recorded through the COD collection workflow.

- **Verified Priority Placement (₹49 Boost)**:
  - Sellers can request priority placement for ₹49 (4900 paise).
  - Boost payments use the manual UPI QR and UTR submission workflow.
  - Priority placement is activated only after an administrator verifies the UPI payment.
  - Boost activation and payment review are recorded in audit events.

- **Server-Side Payment Safety**:
  - Order and boost amounts are calculated and validated on the server.
  - Client-submitted prices are never trusted.
  - Payment verification and administrative review routes are protected by authorization checks.

- **Inventory Concurrency & Reservation Expiry**:
  - Checkout atomically reserves single-unit inventory (`inventory_status="reserved"`).
  - Abandoned eligible reservations automatically expire after 30 minutes via `expire_abandoned_reservations()`, returning unsold devices to `available` status.
