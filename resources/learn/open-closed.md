# Open/closed

> Open for extension, closed for modification: add behaviour by adding code, not by editing code that already works.

## Violates it

```java
double fee(Payment p) {
    switch (p.type) {
        case CARD: return p.amount * 0.02;
        case UPI:  return 0;
        // every new method edits this function
    }
}
```

## Follows it

```java
interface FeePolicy { double fee(double amount); }
class CardFee implements FeePolicy { public double fee(double a) { return a * 0.02; } }
class UpiFee  implements FeePolicy { public double fee(double a) { return 0; } }
```

## Where you see it in industry

Servlet filters and Spring Security's filter chain: you add a filter without editing the dispatcher.

## How to spot a violation

The same `switch` on a type field repeated in several places.

## What an interviewer will ask next

Which axis of change are you betting on? What did the abstraction cost if that change never comes?
