/** One line of the cart. A gift card is as good as cash, so it is never sold for less. */
public record Item(String name, long priceCents, int quantity, boolean giftCard) {
    public long cents() { return priceCents * quantity; }
}
