// No connection.
export class Offline extends Error {}

// Somebody else saved this note since. theirs: { text, version }, what the server has now.
// The office app keeps their text under the id and saves ours as a note of its own, called <id>-copy. Nobody loses words that way, so do the same.
export class Conflict extends Error {
  constructor(theirs) {
    super("The note was changed by somebody else.");
    this.theirs = theirs;
  }
}

// Stands in for the real server.
export class Server {
  constructor() {
    this.notes = new Map();
    this.online = true;
    this.saves = 0;
  }

  // version: the one this text was based on, 0 for a new note. Gives back the new version.
  async saveNote(id, text, version) {
    await new Promise((done) => setTimeout(done, 5));
    if (!this.online) throw new Offline("No connection");
    const now = this.notes.get(id) || { text: "", version: 0 };
    if (now.version !== version) throw new Conflict({ ...now });
    this.saves++;
    this.notes.set(id, { text, version: version + 1 });
    return version + 1;
  }
}
