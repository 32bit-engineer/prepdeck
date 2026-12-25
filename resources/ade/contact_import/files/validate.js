// What is wrong with a contact, or "" when it is fine.
export function problemWith({ name, email }) {
  if (!name || !name.trim()) return "The name is missing";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test((email || "").trim())) return "The email address is not valid";
  return "";
}
