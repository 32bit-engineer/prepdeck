public class RefundService {
    private final PaymentGateway gateway;

    public RefundService(PaymentGateway gateway) {
        this.gateway = gateway;
    }

    public Refund refundAll(Order order, String requestId) {
        return refundPart(order, requestId, left(order));
    }

    public synchronized Refund refundPart(Order order, String requestId, long cents) {
        for (Refund done : order.refunds) {
            if (done.requestId().equals(requestId)) return done;
        }
        if (order.status != Order.Status.PAID && order.status != Order.Status.PARTLY_REFUNDED) {
            throw new RefundException("This order cannot be refunded.");
        }
        if (cents <= 0 || cents > left(order)) {
            throw new RefundException("The amount has to be between 1 and " + left(order) + " cents.");
        }
        gateway.refund(order.id, cents);
        Refund refund = new Refund(requestId, order.id, cents);
        order.refunds.add(refund);
        order.status = left(order) == 0 ? Order.Status.REFUNDED : Order.Status.PARTLY_REFUNDED;
        return refund;
    }

    private long left(Order order) {
        return order.paidCents - order.refunds.stream().mapToLong(Refund::cents).sum();
    }
}
