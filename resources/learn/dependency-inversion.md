# Dependency inversion

> High-level policy should not depend on low-level detail. Both depend on an abstraction, and the abstraction belongs to the policy.

## Violates it

```java
class OrderService {
    private final StripeClient stripe = new StripeClient(); // can't test or swap
    void checkout(Order o) { stripe.charge(o.total()); }
}
```

## Follows it

```java
interface PaymentGateway { void charge(Money amount); }

class OrderService {
    private final PaymentGateway gateway;
    OrderService(PaymentGateway gateway) { this.gateway = gateway; }
    void checkout(Order o) { gateway.charge(o.total()); }
}
class StripeGateway implements PaymentGateway { ... }
```

## Where you see it in industry

JDBC: your code depends on `java.sql` interfaces while the Postgres or MySQL driver is supplied at runtime. Spring's constructor injection is the everyday version.

## How to spot a violation

`new` of a network or database client inside business logic.

## What an interviewer will ask next

Dependency inversion, dependency injection and inversion of control: what is each, precisely?
