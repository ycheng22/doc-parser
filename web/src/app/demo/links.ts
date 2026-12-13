/** Links from the demo page to the code and docs on GitHub. Paths and lines are as of the phase 9 branch. */

export const GITHUB = 'https://github.com/ycheng22/doc-parser';
const BLOB = `${GITHUB}/blob/main`;

/** A link to a file in the repo, optionally to a line or a range of lines. */
export function code(path: string, line?: number, end?: number): string {
  if (!line) return `${BLOB}/${path}`;
  return `${BLOB}/${path}#L${line}${end ? `-L${end}` : ''}`;
}
