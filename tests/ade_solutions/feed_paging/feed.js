import { PAGE_SIZE } from "./config.js";
import { BadRequest } from "./errors.js";

export const canSee = (item, viewer) => !item.private || item.actor === viewer;

const read = (cursor) => {
  const m = /^(\d+)_(\d+)$/.exec(String(cursor));
  if (!m) throw new BadRequest("That cursor is not valid.");
  return { at: Number(m[1]), id: Number(m[2]) };
};

export function listActivity(store, viewer, { limit, cursor } = {}) {
  const asked = Math.floor(Number(limit));
  const size = asked >= 1 ? Math.min(asked, PAGE_SIZE.max) : PAGE_SIZE.default;
  const after = cursor ? read(cursor) : null;
  const rest = store.newestFirst().filter((x) => canSee(x, viewer) && (!after || x.at < after.at || (x.at === after.at && x.id < after.id)));
  const items = rest.slice(0, size), last = items[items.length - 1];
  return { items, next: rest.length > size ? `${last.at}_${last.id}` : null };
}
