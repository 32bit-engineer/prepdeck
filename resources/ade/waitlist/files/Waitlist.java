import java.util.ArrayDeque;
import java.util.Deque;

/** Strictly in the order people joined. Nobody overtakes: that was the main complaint about the old system. */
public class Waitlist {
    private final Deque<Booking> queue = new ArrayDeque<>();

    public void join(Booking booking) { queue.addLast(booking); }

    /** The group that waits longest, or null. */
    public Booking first() { return queue.peekFirst(); }

    public void remove(Booking booking) { queue.remove(booking); }

    public int size() { return queue.size(); }
}
