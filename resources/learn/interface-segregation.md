# Interface segregation

> Do not force a client to depend on methods it does not use.

## Violates it

```java
interface Machine {
    void print(Doc d);
    void scan(Doc d);
    void fax(Doc d);
}
class BasicPrinter implements Machine { /* scan and fax throw */ }
```

## Follows it

```java
interface Printer { void print(Doc d); }
interface Scanner { void scan(Doc d); }
class BasicPrinter implements Printer { ... }
class OfficeCopier implements Printer, Scanner { ... }
```

## Where you see it in industry

Spring Data layers `Repository`, `CrudRepository` and `PagingAndSortingRepository`, so a service can depend on only the operations it needs. `java.io` separates `Closeable` from `Flushable`.

## How to spot a violation

Fat interfaces where most implementations stub out half the methods; mocks with ten unused methods.

## What an interviewer will ask next

How is this different from single responsibility? (Hint: whose point of view is each one taken from?)
