public class RefundService {
    private final PaymentGateway gateway;

    public RefundService(PaymentGateway gateway) {
        this.gateway = gateway;
    }

    /** Gives the whole order back. */
    public Refund refundAll(Order order, String requestId) {
        if (order.status != Order.Status.PAID) {
            throw new RefundException("This order cannot be refunded.");
        }
        gateway.refund(order.id, order.paidCents);
        Refund refund = new Refund(requestId, order.id, order.paidCents);
        order.refunds.add(refund);
        order.status = Order.Status.REFUNDED;
        return refund;
    }

    /** Gives part of the money back. */
    public Refund refundPart(Order order, String requestId, long cents) {
        // TODO
        throw new UnsupportedOperationException("Partial refunds are not built yet");
    }
}
