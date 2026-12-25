// A private item is only for the person who did it.
export const canSee = (item, viewer) => !item.private || item.actor === viewer;

// GET /activity?limit=&cursor=   Both are optional and come from the browser; cursor is the text we sent as `next`.
// Returns { items, next }. next is null when there is nothing more.
export function listActivity(store, viewer, { limit, cursor } = {}) {
  // TODO: page this. For now everything is returned.
  const items = store.newestFirst().filter((item) => canSee(item, viewer));
  return { items, next: null };
}
