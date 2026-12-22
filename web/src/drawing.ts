// where things are in a drawing, without drawing them

export type Spot = { x: number, y: number }
export type Placed = { x?: number, y?: number, points?: [number, number][] }
// what a mark with its name needs beside its place
const GAP = 8, MARK = { width: 160, height: 40 }, LEAST = { width: 320, height: 160 }

export function getExtent(picture: { width: number, height: number } | null, elements: Placed[]) {
  const extent = picture ? { width: picture.width, height: picture.height } : { ...LEAST }
  for (const { x, y, points = [] } of elements) {
    const spots = x === undefined || y === undefined ? points : [...points, [x, y] as const]
    for (const [left, top] of spots) {
      // over the picture there may be a name at its edge, it is not made larger for that
      if (!picture || left > picture.width) extent.width = Math.max(extent.width, left + MARK.width)
      if (!picture || top > picture.height) extent.height = Math.max(extent.height, top + MARK.height)
    }
  }
  return extent
}

/** What was chosen, or as large as there is place for. */
export const getScale = (chosen: number | null, place: number, width: number, least: number) =>
  chosen ?? Math.min(1, Math.max(least, place / width))

/** others are all cards: the ones in the rows between are passed at their side. */
export function makeEdge(from: Spot, to: Spot, width: number, height: number, others: Spot[] = []) {
  const rows = [...new Set(others.map(({ y }) => y))].filter(y => y > from.y && y < to.y).sort((one, other) => one - other)
  if (rows.length) {
    const end = to.x + width / 2
    let x = from.x + width / 2, y = from.y + height, path = `M${x} ${y}`
    for (const row of rows) {
      const cards = others.filter(other => other.y === row), isFree = (place: number) => cards.every(card => place <= card.x || place >= card.x + width)
      const straight = x + (end - x) * (row - y) / (to.y - y)
      const via = [straight, ...cards.flatMap(card => [card.x - GAP, card.x + width + GAP])].filter(isFree)
        .sort((one, other) => Math.abs(one - straight) - Math.abs(other - straight))[0]!
      path += `C${x} ${(y + row) / 2} ${via} ${(y + row) / 2} ${via} ${row}L${via} ${row + height}`
      x = via
      y = row + height
    }
    return `${path}C${x} ${(y + to.y) / 2} ${end} ${(y + to.y) / 2} ${end} ${to.y}`
  }
  if (from.y <= to.y) {
    // in the same row it goes around below
    const isLevel = from.y === to.y, x = from.x + width / 2, y = from.y + height, x2 = to.x + width / 2, y2 = isLevel ? y : to.y
    const bend = isLevel ? 30 : (y2 - y) / 2
    return `M${x} ${y}C${x} ${y + bend} ${x2} ${isLevel ? y2 + bend : y2 - bend} ${x2} ${y2}`
  }
  const x = from.x + width, x2 = to.x + width, y = from.y + height / 2, y2 = to.y + height / 2, side = Math.max(x, x2) + 34
  return `M${x} ${y}C${side} ${y} ${side} ${y2} ${x2} ${y2}`
}

/** The end of an axis: 1, 2, 4 or 10 with zeros, so its half is a whole number too. */
export function tellNumbers(highest: number) {
  for (let unit = 1; ; unit *= 10) for (const step of [1, 2, 4]) if (highest <= step * unit) return step * unit
}
export const tickEvery = (number: number) => [1, 2, 4, 7, 14, 28].find(step => number / step <= 8) ?? Math.ceil(number / 8)
