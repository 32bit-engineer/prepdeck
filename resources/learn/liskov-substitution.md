# Liskov substitution

> Code written against a base type must keep working, unmodified, with any subtype.

## Violates it

```java
class Account {
    void withdraw(double amt) { ... }
}
class FixedDeposit extends Account {
    @Override void withdraw(double amt) {
        throw new UnsupportedOperationException(); // callers of Account now break
    }
}
```

## Follows it

```java
interface Account { double balance(); }
interface Withdrawable extends Account { void withdraw(double amt); }
class Savings implements Withdrawable { ... }
class FixedDeposit implements Account { ... }
```

## Where you see it in industry

A known violation in the JDK: `List.of(1).add(2)` throws, because immutable lists implement an interface that promises mutation. Kotlin avoids it by separating `List` from `MutableList`.

## How to spot a violation

`instanceof` checks before calling a method; overrides that throw or do nothing.

## What an interviewer will ask next

Is a square a rectangle? Which caller assumption decides the answer?
