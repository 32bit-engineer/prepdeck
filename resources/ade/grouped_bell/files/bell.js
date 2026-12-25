import { sentence } from "./words.js";

// What the bell shows when it is opened: { text, at, unread } for each line, the newest line first.
// me: the name of the person who looks. People like their own photos too, and that is no news to them.
export function lines(events, me) {
  // TODO: this is one line for every event
  return events.map((e) => ({ text: sentence(e.kind, [e.userName], e.photoTitle), at: e.at, unread: !e.wasSeen }));
}

// The number on the bell.
export function badge(events, me) {
  return events.filter((e) => !e.wasSeen).length;
}
