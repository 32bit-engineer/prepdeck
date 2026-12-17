# Single responsibility

> A class should have one reason to change.

## Violates it

```java
class Invoice {
    double total() { ... }
    void saveToPostgres() { ... }   // changes when the schema changes
    void emailToCustomer() { ... }  // changes when the mail provider changes
}
```

## Follows it

```java
class Invoice           { double total() { ... } }
class InvoiceRepository { void save(Invoice i) { ... } }
class InvoiceMailer     { void send(Invoice i) { ... } }
```

## Where you see it in industry

Spring's usual split into `@Controller`, `@Service` and `@Repository`. A change to the REST contract does not touch persistence code.

## How to spot a violation

A class named `Manager` or `Util`; tests that need a database to check arithmetic; unrelated PRs always conflicting in one file.

## What an interviewer will ask next

What counts as *one* reason? When does splitting further make the code worse?
