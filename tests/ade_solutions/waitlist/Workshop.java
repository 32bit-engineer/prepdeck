import java.util.ArrayList;
import java.util.List;
import java.util.function.LongSupplier;

public class Workshop {
    private final int capacity;
    private final long startsAt;
    private final LongSupplier clock;
    private final Notifier notifier;
    private final Waitlist waitlist = new Waitlist();
    private final List<Booking> bookings = new ArrayList<>();

    public Workshop(int capacity, long startsAt, LongSupplier clock, Notifier notifier) {
        this.capacity = capacity;
        this.startsAt = startsAt;
        this.clock = clock;
        this.notifier = notifier;
    }

    public int freeSeats() {
        int taken = 0;
        for (Booking b : bookings) {
            if (b.status == Booking.Status.CONFIRMED) taken += b.seats;
        }
        return capacity - taken;
    }

    public Booking book(String email, int seats) {
        if (seats < 1 || seats > capacity) {
            throw new IllegalArgumentException("Between 1 and " + capacity + " seats");
        }
        boolean room = waitlist.size() == 0 && seats <= freeSeats();
        Booking booking = new Booking(email, seats, room ? Booking.Status.CONFIRMED : Booking.Status.WAITING);
        bookings.add(booking);
        if (room) notifier.confirmed(booking);
        else waitlist.join(booking);
        return booking;
    }

    public void cancel(Booking booking) {
        waitlist.remove(booking);
        booking.status = Booking.Status.CANCELLED;
        while (clock.getAsLong() < startsAt && waitlist.first() != null && waitlist.first().seats <= freeSeats()) {
            Booking next = waitlist.first();
            waitlist.remove(next);
            next.status = Booking.Status.CONFIRMED;
            notifier.confirmed(next);
        }
    }
}
