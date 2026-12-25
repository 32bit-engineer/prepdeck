import { Board } from "./board.js";
import { BoardError } from "./errors.js";
import { moveCard } from "./moves.js";

const check = (name, fn) => {
  try {
    fn();
    console.log(`\n@@ PASS ${name}`);
  } catch {
    console.log(`\n@@ FAIL ${name}`);
  }
};
const assert = (ok) => { if (!ok) throw new Error("no"); };
const fresh = () => {
  const board = new Board([{ id: "todo", title: "To do" }, { id: "doing", title: "Doing", maxCards: 2 }, { id: "done", title: "Done", isDone: true }]);
  for (const id of ["a", "b", "c", "d"]) board.addCard("todo", { id, title: `Task ${id}` }, 1);
  board.log.length = 0;
  return board;
};
const ids = (board, column) => board.column(column).cards.map((c) => c.id).join("");
const card = (board, id) => board.whereIs(id).cards.find((c) => c.id === id);
const refused = (board, ...args) => {
  const before = JSON.stringify([board.columns, board.log]);
  try { moveCard(board, ...args); } catch (e) { assert(e instanceof BoardError && JSON.stringify([board.columns, board.log]) === before); return; }
  assert(false);
};

check("other_column", () => { const b = fresh(); moveCard(b, "b", "done", 0, 2); moveCard(b, "d", "done", 0, 3); moveCard(b, "a", "done", 1, 4); assert(ids(b, "todo") === "c" && ids(b, "done") === "dab" && card(b, "a").title === "Task a"); });
check("down", () => { const b = fresh(); moveCard(b, "a", "todo", 2, 2); assert(ids(b, "todo") === "bcad"); });
check("up", () => { const b = fresh(); moveCard(b, "d", "todo", 1, 2); assert(ids(b, "todo") === "adbc"); });
check("bottom", () => { const b = fresh(); moveCard(b, "a", "todo", 9999, 2); moveCard(b, "b", "done", 9999, 2); assert(ids(b, "todo") === "cda" && ids(b, "done") === "b" && b.column("todo").cards.length === 3); });
check("limit", () => { const b = fresh(); moveCard(b, "a", "doing", 0, 2); moveCard(b, "b", "doing", 0, 2); assert(ids(b, "doing") === "ba"); refused(b, "c", "doing", 0, 3); });
check("full_column", () => { const b = fresh(); moveCard(b, "a", "doing", 0, 2); moveCard(b, "b", "doing", 0, 2); moveCard(b, "b", "doing", 1, 3); assert(ids(b, "doing") === "ab"); });
check("finished", () => { const b = fresh(); moveCard(b, "a", "done", 0, 7); assert(card(b, "a").doneAt === 7); moveCard(b, "b", "done", 0, 8); moveCard(b, "a", "done", 0, 9); assert(card(b, "a").doneAt === 7); });
check("reopened", () => { const b = fresh(); moveCard(b, "a", "done", 0, 7); moveCard(b, "a", "todo", 0, 8); assert(card(b, "a").doneAt === null); });
check("log", () => {
  const b = fresh();
  moveCard(b, "a", "doing", 0, 5);
  moveCard(b, "c", "todo", 0, 6);
  assert(JSON.stringify(b.log.map((l) => [l.at, l.card, l.from, l.to])) === '[[5,"a","todo","doing"]]');
});
check("gone", () => { refused(fresh(), "zz", "todo", 0, 2); refused(fresh(), "a", "attic", 0, 2); });
