// Upload handler. text is the content of the file: a header line (name, email, company), then one contact per line.
// Returns { added, skipped, errors }. errors is a list of { line, reason }; line 1 is the header.
export function importContacts(store, text) {
  // TODO
  return { added: 0, skipped: 0, errors: [] };
}
