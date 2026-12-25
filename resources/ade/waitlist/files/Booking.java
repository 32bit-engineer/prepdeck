public class Booking {
    public enum Status { CONFIRMED, WAITING, CANCELLED }

    public final String email;
    public final int seats;
    public Status status;

    public Booking(String email, int seats, Status status) {
        this.email = email;
        this.seats = seats;
        this.status = status;
    }
}
