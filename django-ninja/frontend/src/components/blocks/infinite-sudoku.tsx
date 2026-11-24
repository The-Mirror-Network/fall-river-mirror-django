import { useEffect, useId, useState, type FormEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { cn } from "@/lib/utils";
import {
  CELLS,
  conflictsAt,
  countSolutions,
  emptyGrid,
  generatePuzzle,
  isComplete,
  parseDigit,
  rowOf,
  colOf,
  solveGrid,
  type Difficulty,
  type Digit,
  type Grid,
} from "@/lib/sudoku";

type Mode = "play" | "create";

function cellClass(index: number): string {
  const r = rowOf(index);
  const c = colOf(index);
  return cn(
    "min-h-12 min-w-0 border border-border bg-background text-center font-heading text-lg text-foreground",
    "outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1",
    c % 3 === 0 && "border-l-[3px] border-l-chrome",
    r % 3 === 0 && "border-t-[3px] border-t-chrome",
    c === 8 && "border-r-[3px] border-r-chrome",
    r === 8 && "border-b-[3px] border-b-chrome"
  );
}

export function InfiniteSudoku() {
  const headingId = useId();
  const liveId = useId();
  const errorId = useId();
  const [difficulty, setDifficulty] = useState<Difficulty>("medium");
  const [mode, setMode] = useState<Mode>("play");
  const [givens, setGivens] = useState<boolean[]>(() => Array(CELLS).fill(false));
  const [values, setValues] = useState<Grid>(() => emptyGrid());
  const [status, setStatus] = useState("Dealing a puzzle…");
  const [error, setError] = useState("");
  const [checked, setChecked] = useState(false);
  const [dirty, setDirty] = useState<boolean[]>(() => Array(CELLS).fill(false));

  useEffect(() => {
    deal("medium");
  // First board is dealt on the client so static HTML does not fight hydration.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function deal(nextDifficulty = difficulty) {
    const next = generatePuzzle(nextDifficulty);
    setMode("play");
    setDifficulty(nextDifficulty);
    setGivens(next.puzzle.map((n) => n !== 0));
    setValues(next.puzzle.slice() as Grid);
    setStatus("New puzzle. Solve it, or create your own.");
    setError("");
    setChecked(false);
    setDirty(Array(CELLS).fill(false));
  }

  function startCreate() {
    setMode("create");
    setGivens(Array(CELLS).fill(false));
    setValues(emptyGrid());
    setStatus("Enter clues, then play this puzzle. It has to have one solution.");
    setError("");
    setChecked(false);
    setDirty(Array(CELLS).fill(false));
  }

  function setCell(index: number, digit: Digit) {
    setValues((current) => {
      const next = current.slice() as Grid;
      next[index] = digit;
      return next;
    });
    setError("");
    setChecked(false);
  }

  function onCellInput(index: number, raw: string) {
    setCell(index, parseDigit(raw));
  }

  function onCellBlur(index: number) {
    setDirty((current) => {
      const next = current.slice();
      next[index] = true;
      return next;
    });
  }

  function onCellKeyDown(index: number, event: KeyboardEvent<HTMLInputElement>) {
    const r = rowOf(index);
    const c = colOf(index);
    let next = index;
    if (event.key === "ArrowUp") next = ((r + 8) % 9) * 9 + c;
    else if (event.key === "ArrowDown") next = ((r + 1) % 9) * 9 + c;
    else if (event.key === "ArrowLeft") next = r * 9 + ((c + 8) % 9);
    else if (event.key === "ArrowRight") next = r * 9 + ((c + 1) % 9);
    else if (event.key === "Backspace" || event.key === "Delete") {
      if (!givens[index] || mode === "create") {
        event.preventDefault();
        setCell(index, 0);
      }
      return;
    } else {
      return;
    }
    event.preventDefault();
    document.getElementById(`sudoku-cell-${next}`)?.focus();
  }

  function onCheck() {
    setChecked(true);
    setDirty(Array(CELLS).fill(true));
    if (values.some((n) => n === 0)) {
      setStatus("Still empty squares.");
      return;
    }
    if (isComplete(values)) {
      setStatus("Solved. Deal another whenever you like.");
      return;
    }
    setStatus("Something clashes. Check the marked squares.");
  }

  function onClear() {
    setValues((current) => current.map((n, i) => (givens[i] ? n : 0)) as Grid);
    setChecked(false);
    setDirty(Array(CELLS).fill(false));
    setStatus("Cleared your entries. Clues stay.");
    setError("");
  }

  function onCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const clues = values.filter((n) => n !== 0).length;
    if (clues < 17) {
      setError("A playable puzzle needs at least 17 clues.");
      return;
    }
    if (values.some((_, i) => values[i] !== 0 && conflictsAt(values, i))) {
      setError("Those clues clash. Fix the marked squares.");
      setDirty(values.map((n) => n !== 0));
      return;
    }
    if (countSolutions(values, 2) !== 1) {
      setError("That grid has no unique solution. Add or change clues.");
      return;
    }
    const solved = solveGrid(values);
    if (!solved) {
      setError("Could not solve that grid.");
      return;
    }
    setGivens(values.map((n) => n !== 0));
    setMode("play");
    setError("");
    setChecked(false);
    setDirty(Array(CELLS).fill(false));
    setStatus("Your puzzle. Solve it, then deal another.");
  }

  return (
    <section className="mt-10" aria-labelledby={headingId}>
      <div className="mb-6 flex items-end justify-between gap-4">
        <h2 id={headingId} className="font-heading text-2xl font-bold tracking-tight sm:text-3xl">
          Infinite Sudoku
        </h2>
        <Separator className="flex-1 bg-border" />
      </div>
      <p className="nyt-dek mb-6 max-w-2xl text-base">
        Solve this one, or create your own. New puzzle deals another board —
        as many as you want.
      </p>

      <form
        onSubmit={mode === "create" ? onCreateSubmit : (event) => event.preventDefault()}
        className="max-w-xl"
      >
        <fieldset className="mb-4">
          <legend className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
            Difficulty
          </legend>
          <div className="mt-2 flex flex-wrap gap-4">
            {(["easy", "medium", "hard"] as Difficulty[]).map((level) => (
              <label key={level} className="font-sans text-sm capitalize">
                <input
                  type="radio"
                  name="sudoku-difficulty"
                  value={level}
                  checked={difficulty === level}
                  onChange={() => deal(level)}
                  className="mr-2 accent-foreground"
                />
                {level}
              </label>
            ))}
          </div>
        </fieldset>

        <div
          role="grid"
          aria-labelledby={headingId}
          aria-describedby={liveId}
          className="grid grid-cols-9 border-[3px] border-chrome bg-background"
        >
          {values.map((digit, index) => {
            const given = mode === "play" && givens[index];
            const clash = digit !== 0 && conflictsAt(values, index);
            const showInvalid = clash && (dirty[index] || checked);
            return (
              <div key={index} role="gridcell" className="min-w-0">
                <label htmlFor={`sudoku-cell-${index}`} className="sr-only">
                  Row {rowOf(index) + 1} column {colOf(index) + 1}
                </label>
                <input
                  id={`sudoku-cell-${index}`}
                  name={`sudoku-${index}`}
                  inputMode="numeric"
                  pattern="[1-9]"
                  maxLength={1}
                  autoComplete="off"
                  enterKeyHint="next"
                  readOnly={given}
                  value={digit || ""}
                  aria-invalid={showInvalid || undefined}
                  aria-errormessage={showInvalid ? errorId : undefined}
                  onBlur={() => onCellBlur(index)}
                  onChange={(event) => onCellInput(index, event.target.value)}
                  onKeyDown={(event) => onCellKeyDown(index, event)}
                  className={cn(
                    cellClass(index),
                    "w-full",
                    given && "bg-muted font-semibold",
                    clash && "text-destructive",
                    "user-invalid:border-destructive"
                  )}
                />
              </div>
            );
          })}
        </div>

        <p id={liveId} className="mt-4 font-sans text-sm text-muted-foreground" aria-live="polite">
          {status}
        </p>
        {error ? (
          <p id={errorId} className="mt-2 font-sans text-sm text-destructive" role="alert">
            {error}
          </p>
        ) : (
          <p id={errorId} className="sr-only">
            {showBoardError(values, dirty, checked)}
          </p>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            type="button"
            className="h-12 rounded-none px-4 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
            onClick={() => deal()}
          >
            New puzzle
          </Button>
          {mode === "play" ? (
            <>
              <Button
                type="button"
                variant="outline"
                className="h-12 rounded-none px-4 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
                onClick={onCheck}
              >
                Check
              </Button>
              <Button
                type="button"
                variant="outline"
                className="h-12 rounded-none px-4 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
                onClick={onClear}
              >
                Clear
              </Button>
              <Button
                type="button"
                variant="outline"
                className="h-12 rounded-none px-4 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
                onClick={startCreate}
              >
                Create puzzle
              </Button>
            </>
          ) : (
            <Button
              type="submit"
              variant="outline"
              className="h-12 rounded-none px-4 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
            >
              Play this puzzle
            </Button>
          )}
        </div>
      </form>
    </section>
  );
}

function showBoardError(values: Grid, dirty: boolean[], checked: boolean): string {
  const clash = values.some((n, i) => n !== 0 && conflictsAt(values, i) && (dirty[i] || checked));
  return clash ? "That number already appears in its row, column, or box." : "";
}
