import { isFull } from "./board.js";
import { BoardError } from "./errors.js";

export function moveCard(board, cardId, toColumnId, index, now) {
  const from = board.whereIs(cardId), to = board.column(toColumnId);
  if (from !== to && isFull(to)) throw new BoardError(`${to.title} is full.`);
  const [card] = from.cards.splice(from.cards.findIndex((c) => c.id === cardId), 1);
  to.cards.splice(index, 0, card);
  if (from === to) return;
  if (!to.isDone) card.doneAt = null;
  else if (!from.isDone) card.doneAt = now;
  board.log.push({ at: now, card: cardId, from: from.id, to: to.id });
}
