# Design notes

## Order statuses

```mermaid
stateDiagram-v2
    [*] --> Pending: order placed, stock reserved
    Pending --> Paid: payment verified
    Pending --> Cancelled: cancelled or not paid in time
    Paid --> Packed
    Paid --> Cancelled: refund due
    Packed --> Shipped
    Packed --> Cancelled: staff only, refund due
    Shipped --> Delivered
```

`Order.NEXT` holds these moves. Any other change is refused.

## Main tables

```mermaid
erDiagram
    USER ||--o{ ADDRESS : saves
    USER ||--o{ ORDER : places
    CATEGORY ||--o{ PRODUCT : groups
    PRODUCT ||--o{ STOCK_MOVEMENT : "explains stock of"
    ORDER ||--|{ ORDER_ITEM : contains
    PRODUCT ||--o{ ORDER_ITEM : "sold as"
    ORDER ||--o{ PAYMENT : "paid by"
    ORDER ||--o{ REFUND : owes
    ORDER ||--o{ ORDER_EVENT : logs
    ORDER_ITEM ||--o{ RETURN_REQUEST : "returned by"
```

## Decisions

**Stock is reserved when the order is placed, not when it is paid.** Two people can't then pay for
the same last item. Unpaid orders give their stock back after `ORDER_HOLD_MINUTES`.

**Rows are locked while they change.** Placing an order locks its products in ID order, so two
orders with the same products wait for each other instead of deadlocking. A database rule also
stops stock from going below zero.

**A payment counts only when its signature is right.** Opening a page never marks an order paid.
The browser return and the webhook both end in `confirm_payment`, which is safe to run twice. A
payment for an order that was already cancelled creates a refund to send.

**Orders keep their own copy of names, prices, GST rates and the address.** Later edits don't
change old orders or invoices.

**Prices include GST.** Tax is taken out of the price for each line. Orders within the shop's
state show CGST and SGST. Orders to other states show IGST.

**Invoice numbers run in one series per financial year** with no gaps, from a locked counter.
