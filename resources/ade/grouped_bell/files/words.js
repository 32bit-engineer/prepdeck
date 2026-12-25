const DID = { like: "liked", comment: "commented on", follow: "followed you" };

// ["Ann"] -> "Ann", ["Ann", "Bo"] -> "Ann and Bo", and from three names on "Ann, Bo and 1 other", "Ann, Bo and 5 others"
export function nameList(names) {
  if (names.length <= 2) return names.join(" and ");
  const rest = names.length - 2;
  return `${names[0]}, ${names[1]} and ${rest} other${rest === 1 ? "" : "s"}`;
}

// The names come newest first.
export function sentence(kind, names, post) {
  return `${nameList(names)} ${DID[kind]}${post ? ` "${post}"` : ""}`;
}
