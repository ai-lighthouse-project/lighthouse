// The reader's own chat views (lighthouse_home.py's `view_names`/`view_file` and the page's /api/views, /views/<name>,
// moved here: DESIGN.md "Apps: plan" G.2): each a script of the reader's, <folder>/<name>.js in Chat's data folder,
// which Chat loads once it is drawn (the view's features/chat/own-views.ts, through its host's `ownViews` and
// `loadOwnView`).
//
//   names()      the views, by name (the .js files there, a name of letters, digits, ".", "_" and "-"), sorted
//   script(name) one's bytes; null: not one of names() -- no other file is ever read
import fs from "node:fs";
import path from "node:path";

const VIEW_FILE = /^[A-Za-z0-9][A-Za-z0-9._-]*\.js$/;

export class Views {
  readonly folder: string;

  constructor(folder: string) {
    this.folder = folder;
  }

  names(): string[] {
    let names: string[];
    try {
      names = fs.readdirSync(this.folder);
    } catch {
      return [];
    }
    return names
      .filter((n) => {
        if (!VIEW_FILE.test(n)) return false;
        try {
          return fs.statSync(path.join(this.folder, n)).isFile(); // (a link to a file is one)
        } catch {
          return false;
        }
      })
      .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  }

  script(name: string): Uint8Array | null {
    if (!this.names().includes(name)) return null;
    try {
      return fs.readFileSync(path.join(this.folder, name));
    } catch {
      return null;
    }
  }
}
