// rows which belong to each other by how far they are indented

/** Names from the top down to every row, so a row is known again after the next answer. */
export function getPaths(names: string[], indents: number[]) {
  const above: string[] = []
  return names.map((name, index) => {
    above.length = indents[index]!
    above.push(name)
    return JSON.stringify(above)
  })
}
export const getParents = (indents: number[]) => indents.map((indent, index) => (indents[index + 1] ?? 0) > indent)
export function isShown(path: string, closed: ReadonlySet<string>) {
  const names = JSON.parse(path) as string[]
  return !names.some((_, index) => index > 0 && closed.has(JSON.stringify(names.slice(0, index))))
}
