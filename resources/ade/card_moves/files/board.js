import { BoardError } from "./errors.js";

// A column: { id, title, maxCards, isDone, cards }
//   maxCards: how many it may hold, null for as many as you like. isDone: work in here counts as finished.
//   cards: from top to bottom.
// A card: { id, title, doneAt }. doneAt: when it was finished, null while it is not. The weekly report counts these.
export class Board {
  constructor(columns) {
    this.columns = columns.map((c) => ({ maxCards: null, isDone: false, cards: [], ...c }));
    this.log = []; // { at, card, from, to } with ids of columns: one entry each time a card gets into another column. The flow chart is drawn from it.
  }

  column(id) {
    const column = this.columns.find((c) => c.id === id);
    if (!column) throw new BoardError("This column does not exist any more.");
    return column;
  }

  // The column a card is in.
  whereIs(cardId) {
    const column = this.columns.find((c) => c.cards.some((card) => card.id === cardId));
    if (!column) throw new BoardError("This card does not exist any more.");
    return column;
  }

  addCard(columnId, { id, title }, now) {
    const column = this.column(columnId);
    if (isFull(column)) throw new BoardError(`${column.title} is full.`);
    column.cards.push({ id, title, doneAt: column.isDone ? now : null });
    this.log.push({ at: now, card: id, from: null, to: columnId });
  }
}

export const isFull = (column) => column.maxCards !== null && column.cards.length >= column.maxCards;
