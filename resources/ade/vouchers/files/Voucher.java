import java.time.LocalDate;

/** Takes off either a percentage or a fixed number of cents; the other one is 0. lastDay is printed on the voucher as "valid until". */
public record Voucher(String code, int percent, long cents, long minimumCents, LocalDate lastDay) {}
