/** requestId comes from the support screen: one per press of the button, and the same again when the browser repeats the request. */
public record Refund(String requestId, String orderId, long cents) {}
