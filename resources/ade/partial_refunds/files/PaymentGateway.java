/** The payment provider. Money really moves here. */
public interface PaymentGateway {
    /** Throws GatewayException when the money was not sent. */
    void refund(String orderId, long cents);

    class GatewayException extends RuntimeException {
        public GatewayException(String message) { super(message); }
    }
}
