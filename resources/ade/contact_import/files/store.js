export class ContactStore {
  constructor() {
    this.byEmail = new Map();
  }

  find(email) {
    return this.byEmail.get(email.trim().toLowerCase());
  }

  // Replaces a contact that has the same email.
  save({ name, email, company = "" }) {
    this.byEmail.set(email.trim().toLowerCase(), { name: name.trim(), email: email.trim(), company: company.trim() });
  }

  get size() {
    return this.byEmail.size;
  }
}
