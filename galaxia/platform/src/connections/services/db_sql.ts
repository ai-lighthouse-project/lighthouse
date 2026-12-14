// A statement's words, as the database client reads them (db_client.ts): its first word, the savepoint it names, and
// whether it is more than one statement. No connection, no state.

const LEAD = /^(?:\s+|--[^\n]*(?:\n|$)|\/\*[\s\S]*?(?:\*\/|$))*/;

/** A statement's first word, upper case ("" for none), its leading spaces and comments passed over. */
export function keyword(sql: string): string {
  const lead = LEAD.exec(sql);
  const rest = sql.slice(lead ? lead[0].length : 0);
  const word = /^[A-Za-z]+/.exec(rest);
  return word ? word[0].toUpperCase() : "";
}

/** The savepoint a SAVEPOINT or RELEASE statement names, as SQLite compares them. */
export function savepointName(sql: string): string | null {
  const lead = LEAD.exec(sql);
  const rest = sql.slice(lead ? lead[0].length : 0);
  const m = /^[A-Za-z]+\s*(?:SAVEPOINT\s+)?("[^"]*"|`[^`]*`|\[[^\]]*\]|[A-Za-z_][A-Za-z0-9_]*)/i.exec(rest);
  if (!m) return null;
  let name = m[1];
  if ('"`['.includes(name[0])) name = name.slice(1, -1);
  return name.toLowerCase();
}

/** Whether `sql` holds more than one statement (a `;` outside quotes and comments, with more after it). */
export function isScript(sql: string): boolean {
  let i = 0;
  const n = sql.length;
  while (i < n) {
    const c = sql[i];
    if (c === "'" || c === '"' || c === "`") {
      const end = sql.indexOf(c, i + 1);
      i = end < 0 ? n : end + 1;
    } else if (c === "[") {
      const end = sql.indexOf("]", i + 1);
      i = end < 0 ? n : end + 1;
    } else if (c === "-" && sql[i + 1] === "-") {
      const end = sql.indexOf("\n", i);
      i = end < 0 ? n : end + 1;
    } else if (c === "/" && sql[i + 1] === "*") {
      const end = sql.indexOf("*/", i + 2);
      i = end < 0 ? n : end + 2;
    } else if (c === ";") {
      return keyword(sql.slice(i + 1)) !== "";
    } else i++;
  }
  return false;
}
