/** 9×9 Sudoku: 0 is empty, 1–9 are digits. Cells are row-major 0..80. */

export type Digit = 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9
export type Grid = Digit[]
export type Difficulty = "easy" | "medium" | "hard"

export const SIZE = 9
export const CELLS = 81

const HOLES: Record<Difficulty, number> = {
  easy: 36,
  medium: 46,
  hard: 54,
}

export function rowOf(i: number): number {
  return Math.floor(i / SIZE)
}

export function colOf(i: number): number {
  return i % SIZE
}

export function emptyGrid(): Grid {
  return Array(CELLS).fill(0) as Grid
}

export function cloneGrid(grid: Grid): Grid {
  return grid.slice() as Grid
}

function peers(index: number): number[] {
  const r = rowOf(index)
  const c = colOf(index)
  const br = Math.floor(r / 3) * 3
  const bc = Math.floor(c / 3) * 3
  const seen = new Set<number>([index])
  const out: number[] = []
  const add = (i: number) => {
    if (seen.has(i)) return
    seen.add(i)
    out.push(i)
  }
  for (let k = 0; k < SIZE; k++) {
    add(r * SIZE + k)
    add(k * SIZE + c)
  }
  for (let dr = 0; dr < 3; dr++) {
    for (let dc = 0; dc < 3; dc++) {
      add((br + dr) * SIZE + (bc + dc))
    }
  }
  return out
}

const PEERS: number[][] = Array.from({ length: CELLS }, (_, i) => peers(i))

export function canPlace(grid: Grid, index: number, digit: Digit): boolean {
  if (digit === 0) return true
  for (const p of PEERS[index]) {
    if (grid[p] === digit) return false
  }
  return true
}

export function conflictsAt(grid: Grid, index: number): boolean {
  const digit = grid[index]
  if (!digit) return false
  return PEERS[index].some((p) => grid[p] === digit)
}

export function isComplete(grid: Grid): boolean {
  return grid.every((n) => n !== 0) && grid.every((_, i) => !conflictsAt(grid, i))
}

function shuffle<T>(items: T[]): T[] {
  const next = items.slice()
  for (let i = next.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[next[i], next[j]] = [next[j], next[i]]
  }
  return next
}

function seedComplete(): Grid {
  const grid = emptyGrid()
  for (let r = 0; r < SIZE; r++) {
    for (let c = 0; c < SIZE; c++) {
      grid[r * SIZE + c] = ((((r * 3 + Math.floor(r / 3) + c) % SIZE) + 1) as Digit)
    }
  }
  return grid
}

export function completeGrid(): Grid {
  const grid = seedComplete()
  const map = shuffle([1, 2, 3, 4, 5, 6, 7, 8, 9] as Digit[])
  for (let i = 0; i < CELLS; i++) {
    grid[i] = map[grid[i] - 1]
  }

  const applyRows = (fromBand: number, toBand: number, order: number[], source: Grid) => {
    for (let i = 0; i < 3; i++) {
      const src = fromBand * 3 + order[i]
      const dst = toBand * 3 + i
      for (let c = 0; c < SIZE; c++) {
        grid[dst * SIZE + c] = source[src * SIZE + c]
      }
    }
  }
  const applyCols = (fromStack: number, toStack: number, order: number[], source: Grid) => {
    for (let i = 0; i < 3; i++) {
      const src = fromStack * 3 + order[i]
      const dst = toStack * 3 + i
      for (let r = 0; r < SIZE; r++) {
        grid[r * SIZE + dst] = source[r * SIZE + src]
      }
    }
  }

  for (let band = 0; band < 3; band++) {
    const source = cloneGrid(grid)
    applyRows(band, band, shuffle([0, 1, 2]), source)
  }
  for (let stack = 0; stack < 3; stack++) {
    const source = cloneGrid(grid)
    applyCols(stack, stack, shuffle([0, 1, 2]), source)
  }
  const bandOrder = shuffle([0, 1, 2])
  const afterBands = cloneGrid(grid)
  for (let i = 0; i < 3; i++) {
    applyRows(bandOrder[i], i, [0, 1, 2], afterBands)
  }
  const stackOrder = shuffle([0, 1, 2])
  const afterStacks = cloneGrid(grid)
  for (let i = 0; i < 3; i++) {
    applyCols(stackOrder[i], i, [0, 1, 2], afterStacks)
  }
  return grid
}

function findEmpty(grid: Grid): number {
  return grid.findIndex((n) => n === 0)
}

export function countSolutions(start: Grid, limit = 2): number {
  const grid = cloneGrid(start)
  let found = 0
  function search(): boolean {
    if (found >= limit) return true
    const i = findEmpty(grid)
    if (i < 0) {
      found += 1
      return found >= limit
    }
    for (let n = 1; n <= 9; n++) {
      const digit = n as Digit
      if (!canPlace(grid, i, digit)) continue
      grid[i] = digit
      if (search()) {
        grid[i] = 0
        return true
      }
      grid[i] = 0
    }
    return false
  }
  search()
  return found
}

export function solveGrid(start: Grid): Grid | null {
  const grid = cloneGrid(start)
  function search(): boolean {
    const i = findEmpty(grid)
    if (i < 0) return true
    for (const digit of shuffle([1, 2, 3, 4, 5, 6, 7, 8, 9] as Digit[])) {
      if (!canPlace(grid, i, digit)) continue
      grid[i] = digit
      if (search()) return true
      grid[i] = 0
    }
    return false
  }
  return search() ? grid : null
}

export type Puzzle = {
  puzzle: Grid
  solution: Grid
  difficulty: Difficulty
}

export function generatePuzzle(difficulty: Difficulty = "medium"): Puzzle {
  const solution = completeGrid()
  const puzzle = cloneGrid(solution)
  const holes = HOLES[difficulty]
  for (const i of shuffle([...Array(CELLS).keys()])) {
    const filled = puzzle.filter((n) => n !== 0).length
    if (CELLS - filled >= holes) break
    const saved = puzzle[i]
    puzzle[i] = 0
    if (countSolutions(puzzle, 2) !== 1) {
      puzzle[i] = saved
    }
  }
  return { puzzle, solution, difficulty }
}

export function parseDigit(raw: string): Digit {
  const n = Number.parseInt(raw.replace(/\D/g, "").slice(-1), 10)
  if (n >= 1 && n <= 9) return n as Digit
  return 0
}
