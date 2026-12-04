/** Small, dependency-free game logic used by Atlas Arcade. */

export const EMPTY_BOARD = Object.freeze(Array(9).fill(null));

const MINIMAX_CACHE = new Map();

const LINES = [
  [0, 1, 2], [3, 4, 5], [6, 7, 8],
  [0, 3, 6], [1, 4, 7], [2, 5, 8],
  [0, 4, 8], [2, 4, 6],
];

export function winner(board) {
  if (!Array.isArray(board) || board.length !== 9) return null;
  for (const [a, b, c] of LINES) {
    if (board[a] && board[a] === board[b] && board[a] === board[c]) return board[a];
  }
  return board.every(Boolean) ? "draw" : null;
}

export function legalMoves(board) {
  if (!Array.isArray(board) || board.length !== 9 || winner(board)) return [];
  return board.flatMap((cell, index) => cell == null ? [index] : []);
}

export function placeMark(board, index, mark) {
  if (!Array.isArray(board) || board.length !== 9) throw new TypeError("A board must contain nine cells.");
  if (!Number.isInteger(index) || index < 0 || index >= 9) throw new RangeError("The move must be a cell from 0 to 8.");
  if (mark !== "X" && mark !== "O") throw new TypeError("A mark must be X or O.");
  if (winner(board) || board[index] != null) throw new Error("That move is not available.");
  const next = board.slice();
  next[index] = mark;
  return next;
}

function minimax(board, turn, ai, opponent, depth) {
  const key = `${board.map((cell) => cell ?? ".").join("")}|${turn}|${ai}|${depth}`;
  const cached = MINIMAX_CACHE.get(key);
  if (cached !== undefined) return cached;
  const result = winner(board);
  if (result === ai) return 10 - depth;
  if (result === opponent) return depth - 10;
  if (result === "draw") return 0;

  const moves = legalMoves(board);
  let best;
  if (turn === ai) {
    best = -Infinity;
    for (const index of moves) best = Math.max(best, minimax(placeMark(board, index, ai), opponent, ai, opponent, depth + 1));
  } else {
    best = Infinity;
    for (const index of moves) best = Math.min(best, minimax(placeMark(board, index, opponent), ai, ai, opponent, depth + 1));
  }
  if (MINIMAX_CACHE.size > 50000) MINIMAX_CACHE.clear();
  MINIMAX_CACHE.set(key, best);
  return best;
}

/** Perfect-play move. Returns null if the game is already over or no move is legal. */
export function chooseAiMove(board, ai = "O") {
  if (ai !== "X" && ai !== "O") throw new TypeError("The AI mark must be X or O.");
  const moves = legalMoves(board);
  if (!moves.length) return null;
  const opponent = ai === "X" ? "O" : "X";
  let bestScore = -Infinity;
  let bestMove = null;
  // Centre, corners, then edges: deterministic and strategically sound tie-breaking.
  const preference = [4, 0, 2, 6, 8, 1, 3, 5, 7];
  for (const index of preference) {
    if (!moves.includes(index)) continue;
    const score = minimax(placeMark(board, index, ai), opponent, ai, opponent, 1);
    if (score > bestScore) {
      bestScore = score;
      bestMove = index;
    }
  }
  return bestMove;
}

const MEMORY_SYMBOLS = ["◆", "●", "▲", "■", "★", "♥", "☀", "✦"];

/** Create a shuffled 16-card deck (eight pairs). A seeded RNG can be injected for tests. */
export function createMemoryDeck(random = Math.random) {
  if (typeof random !== "function") throw new TypeError("random must be a function.");
  const cards = MEMORY_SYMBOLS.flatMap((symbol, pair) => [
    { id: `${pair}-a`, pair, symbol },
    { id: `${pair}-b`, pair, symbol },
  ]);
  for (let i = cards.length - 1; i > 0; i -= 1) {
    const r = Number(random());
    if (!Number.isFinite(r) || r < 0 || r >= 1) throw new RangeError("random must return a number in [0, 1).");
    const j = Math.floor(r * (i + 1));
    [cards[i], cards[j]] = [cards[j], cards[i]];
  }
  return cards;
}
