/** The refund is not allowed. The message is shown to support. */
public class RefundException extends RuntimeException {
    public RefundException(String message) { super(message); }
}
