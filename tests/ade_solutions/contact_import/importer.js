import { parseCsv } from "./csv.js";
import { ImportError } from "./errors.js";
import { problemWith } from "./validate.js";

export function importContacts(store, text) {
  const [head, ...rows] = parseCsv(text);
  const at = Object.fromEntries(head.map((title, i) => [title.trim().toLowerCase(), i]));
  if (at.email === undefined || at.name === undefined) throw new ImportError("The file needs a name and an email column.");
  const result = { added: 0, skipped: 0, errors: [] };
  rows.forEach((cells, i) => {
    if (cells.every((c) => !c.trim())) return;
    const contact = { name: cells[at.name] || "", email: cells[at.email] || "", company: cells[at.company] || "" };
    const reason = problemWith(contact);
    if (reason) result.errors.push({ line: i + 2, reason });
    else if (store.find(contact.email)) result.skipped++;
    else { store.save(contact); result.added++; }
  });
  return result;
}
