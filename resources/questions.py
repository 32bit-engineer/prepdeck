"""Written design questions, one per LLD and HLD topic, so those can be practised without an AI key."""

_LLD = {
    "Parking Lot": ("A building has several floors of parking spots in three sizes. Vehicles get a ticket on entry and pay on exit.", "Park a vehicle in a suitable spot|Free the spot and compute the fee from the duration|Report free spots per floor and size", "A second pricing rule or vehicle type can be added without editing existing classes|Two gates never hand out the same spot"),
    "LRU / LFU Cache": ("Build an in-memory cache with a fixed capacity and a pluggable eviction policy.", "get(key) and put(key, value) in constant time|Evict least recently used, or least frequently used|Optional expiry per entry", "Safe under concurrent access|Switching policy does not change callers"),
    "Rate Limiter (in-process)": ("A library that decides whether a request from a client may proceed.", "allow(clientId) returns yes or no|Support fixed window, sliding window and token bucket|Different limits per client tier", "Correct under many threads|Idle clients do not use memory forever"),
    "Splitwise / Expense Sharing": ("Friends record shared expenses and see who owes whom.", "Add an expense split equally, by exact amounts or by percentage|Show balances per person and per group|Settle a debt", "Amounts never lose a paisa to rounding|Suggest the fewest payments that settle a group"),
    "BookMyShow / Movie Booking": ("Users pick a show, choose seats and pay for them.", "List shows for a movie in a city|Hold chosen seats for a few minutes|Confirm on payment, release on failure or timeout", "A seat is never sold twice|New seat categories and price rules are easy to add"),
    "Elevator System": ("A building with several lifts serving calls from floors and from inside the cars.", "Handle hall calls and car calls|Choose which lift answers|Move, stop, open and close doors", "The scheduling strategy can be swapped|A lift out of service gets no calls"),
    "Vending Machine": ("A machine sells items from slots and takes coins and notes.", "Select an item and pay for it|Return change|Restock and collect cash", "Refuse a sale it cannot give change for|Every state rejects actions that do not belong to it"),
    "Snake & Ladder / Chess": ("Design a turn-based board game for two or more players. Choose Snake and Ladder or chess.", "Set up the board and players|Validate and apply a move|Detect the end of the game", "New piece or cell types do not change the game loop|Moves can be replayed"),
    "Logging Framework": ("A logging library used by the rest of an application.", "Log at levels and filter by level|Write to console, file or a remote sink|Configure format per sink", "Callers are not slowed by a slow sink|Lines from many threads never interleave"),
    "In-memory Pub-Sub / Message Queue": ("Publishers send messages to topics, and subscribers receive them.", "Create topics, publish and subscribe|Each subscriber group tracks its own offset|Retry a failed delivery", "Order is kept within a topic|A slow subscriber does not block others"),
    "Hotel Booking (inventory + holds)": ("Guests search rooms by date range and book one.", "Search availability for dates|Hold a room, then confirm or release|Cancel with a refund policy", "No double booking for overlapping dates|Pricing can vary by date"),
    "Wallet / Payment Gateway": ("Users keep a balance, add money and pay others.", "Top up, transfer and pay a merchant|Keep a ledger of every movement|Refund a payment", "A retried request is applied once|Balances never go negative under concurrency"),
    "Workflow Engine (DAG of steps)": ("Run a set of steps where some depend on others.", "Define steps and their dependencies|Run independent steps in parallel|Retry, and resume after a failure", "Reject cycles|New step types plug in"),
    "Cab Booking": ("Riders request a cab and nearby drivers accept.", "Track driver location and availability|Match a rider to a driver|Move a trip through its states and price it", "A driver gets one trip at a time|Matching and pricing are swappable"),
    "Inventory & Order Management": ("A shop keeps stock in warehouses and takes orders against it.", "Add and adjust stock|Reserve stock for an order|Ship, cancel and return", "Stock never goes below zero|Low stock raises an alert"),
    "Notification Service (multi-channel)": ("One service sends email, SMS and push messages for other teams.", "Send from a template with variables|Respect user preferences|Retry and record the outcome", "A new channel is one new class|The same event is not sent twice"),
    "Task Scheduler (cron-like)": ("Run tasks once later or repeatedly on a schedule.", "Schedule, cancel and list tasks|Run with a pool of workers|Retry with backoff", "Due tasks start on time without busy waiting|A long task does not delay others"),
    "Library Management": ("Members borrow and return copies of books.", "Search by title or author|Lend, return and reserve a copy|Charge fines for late returns", "Several copies per title|Borrowing limits differ by member type"),
}
_HLD = {
    "URL Shortener": ("Turn long links into short ones and redirect visitors.", "Create a short link, optionally with a chosen name and expiry|Redirect|Count clicks", "100 million new links a month|Reads are 100 times writes|Redirect in under 50 ms"),
    "Distributed Rate Limiter": ("Limit requests per client across a fleet of API servers.", "Rules per client and per endpoint|Reject with a retry time|Change rules without a deploy", "1 million requests a second|Adds under 5 ms|Keeps working when a node fails"),
    "Notification System": ("Deliver push, SMS and email messages for many products.", "Send now or later|User preferences and opt out|Delivery status", "50 million messages a day|Urgent messages are not stuck behind campaigns|No duplicates"),
    "Chat App (WhatsApp)": ("One to one and group messaging on phones.", "Send and receive in real time|Delivered and read receipts|Offline delivery", "50 million daily users|Messages arrive in order per chat|No message lost"),
    "News Feed": ("Users follow others and see their posts in a feed.", "Publish a post|Read a ranked feed|Follow and unfollow", "200 million daily users|Some accounts have millions of followers|Feed loads under 200 ms"),
    "Distributed Cache": ("A shared cache cluster used by many services.", "get, set and delete with expiry|Eviction when full|Add and remove nodes", "10 million operations a second|Sub-millisecond reads|Few keys move when nodes change"),
    "Travel/Hotel Booking with Supplier Aggregation": ("Search and book rooms that come from many external suppliers.", "Search across suppliers|Show one entry per hotel|Book and cancel", "Suppliers are slow and fail|Prices change often|Never charge without a booking"),
    "Payment System": ("Take payments for an online business through external processors.", "Charge, refund and query a payment|Ledger and reconciliation|Webhooks to merchants", "Exactly once in effect|Auditable|99.99 percent availability"),
    "Ride Hailing (Uber)": ("Match riders with nearby drivers and track trips.", "Driver location updates|Matching and pricing|Trip lifecycle", "1 million active drivers updating every few seconds|Match within seconds|Regional failures stay regional"),
    "Typeahead / Autocomplete": ("Suggest queries as a user types.", "Top suggestions for a prefix|Learn from what people search|Block unwanted terms", "100 thousand requests a second|Under 100 ms|Trends appear within an hour"),
    "Distributed Job Scheduler / Workflow Orchestrator": ("Run scheduled and dependent jobs across many workers.", "Submit one-off, recurring and dependent jobs|Retries and timeouts|History and status", "10 million jobs a day|A job runs at least once|No single point of failure"),
    "Flash-sale Ticket Booking": ("Sell a limited number of tickets to a very large crowd at one instant.", "Queue buyers|Hold and pay|Release unpaid holds", "1 million users for 50 thousand seats|No overselling|Fair ordering"),
    "Video Streaming": ("Upload videos and stream them to viewers.", "Upload and process|Play with quality that adapts|Resume where you left off", "500 hours uploaded a minute|Global viewers|Playback starts within two seconds"),
    "Search with Elasticsearch": ("Full text search over a product catalogue that lives in a database.", "Search with filters and sorting|Keep the index in step with the database|Rebuild the index without downtime", "50 million documents|Changes visible within seconds|Typos still match"),
    "Multi-tenant SaaS with SSO/RBAC": ("A product sold to companies, each with its own users and permissions.", "Tenant onboarding|Single sign on|Roles and permission checks", "No tenant sees another's data|Permission checks under 10 ms|One large tenant cannot starve the rest"),
    "Metrics & Logging Platform": ("Collect metrics and logs from thousands of servers.", "Ingest, query and graph|Alerts|Retention tiers", "10 million data points a second|Recent data queryable within seconds|Cost matters"),
    "Kafka-based Event Pipeline": ("Move business events from services to consumers and a warehouse.", "Publish and consume events|Schema changes|Replay and dead letters", "500 thousand events a second|Order per entity|Effectively once processing"),
    "Key-Value Store": ("A durable distributed store of keys and values.", "put, get and delete|Replication|Tunable consistency", "Petabytes of data|Survives node loss|Low write latency"),
    "Web Crawler": ("Fetch and store pages from across the web.", "Follow links from seeds|Respect robots rules|Revisit changing pages", "1 billion pages a month|Polite to each site|Skips duplicates and traps"),
    "Google Docs (collaborative editing)": ("Several people edit one document at the same time.", "Live edits and cursors|History and restore|Sharing and permissions", "Everyone converges to the same text|Edits show within 200 ms|Works through brief disconnects"),
}


def topics(interview_type: str) -> list:
    return list({"lld": _LLD, "system_design": _HLD}.get(interview_type, {}))


def statement(interview_type: str, topic: str) -> str:
    """The written question for this topic, or "" when there is none."""
    entry = {"lld": _LLD, "system_design": _HLD}.get(interview_type, {}).get(topic)
    if not entry:
        return ""
    summary, must, limits = entry
    bullets = lambda text: "\n".join(f"- {item}" for item in text.split("|"))
    ask = ("Give the classes and interfaces with their responsibilities, then write the main flows in code."
           if interview_type == "lld" else "Cover the requirements, estimates, APIs, data model and architecture diagram, then where it breaks and how you fix that.")
    return f"# {topic}\n\n{summary}\n\n## What it must do\n\n{bullets(must)}\n\n## {'Qualities' if interview_type == 'lld' else 'Scale and constraints'}\n\n{bullets(limits)}\n\n{ask}"
