import test from "node:test";
import assert from "node:assert/strict";
import { chooseAiMove, createMemoryDeck, legalMoves, placeMark, winner } from "./logic.mjs";

function seeded(seed) {
  let x = seed >>> 0;
  return () => {
    x = (1664525 * x + 1013904223) >>> 0;
    return x / 0x100000000;
  };
}

test("tic-tac-toe validates moves and detects every line", () => {
  const lines = [
    [0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6],
  ];
  for (const line of lines) {
    const board = Array(9).fill(null);
    for (const cell of line) board[cell] = "X";
    assert.equal(winner(board), "X");
  }
  assert.equal(winner(["X", "O", "X", "X", "O", "O", "O", "X", "X"]), "draw");
  assert.equal(winner(Array(9).fill(null)), null);
  assert.throws(() => placeMark(Array(9).fill(null), 9, "X"), RangeError);
  assert.throws(() => placeMark(["X", null, null, null, null, null, null, null, null], 0, "O"), /not available/);
});

test("perfect Atlas play never loses from the opening position against any human move sequence", () => {
  let leaves = 0;
  const outcomes = { win: 0, draw: 0 };
  function explore(board, humanTurn) {
    const result = winner(board);
    if (result) {
      leaves += 1;
      assert.notEqual(result, "X", `Atlas lost from board ${board.join("")}`);
      outcomes[result === "O" ? "win" : "draw"] += 1;
      return;
    }
    if (humanTurn) {
      for (const move of legalMoves(board)) explore(placeMark(board, move, "X"), false);
      return;
    }
    const move = chooseAiMove(board, "O");
    assert.notEqual(move, null);
    explore(placeMark(board, move, "O"), true);
  }
  explore(Array(9).fill(null), true);
  assert.ok(leaves > 100);
  assert.equal(outcomes.win + outcomes.draw, leaves);
});

test("Atlas always returns an empty square and never changes the input board", () => {
  const random = seeded(0xA71A5);
  for (let game = 0; game < 2000; game += 1) {
    let board = Array(9).fill(null);
    let humanTurn = true;
    while (!winner(board)) {
      if (humanTurn) {
        const moves = legalMoves(board);
        board = placeMark(board, moves[Math.floor(random() * moves.length)], "X");
      } else {
        const before = board.slice();
        const move = chooseAiMove(board, "O");
        assert.ok(legalMoves(board).includes(move));
        assert.deepEqual(board, before);
        board = placeMark(board, move, "O");
      }
      humanTurn = !humanTurn;
    }
    assert.notEqual(winner(board), "X");
  }
});

test("memory deck has exactly eight unique pairs and 16 unique cards in 2000 shuffles", () => {
  for (let seed = 1; seed <= 2000; seed += 1) {
    const deck = createMemoryDeck(seeded(seed));
    assert.equal(deck.length, 16);
    assert.equal(new Set(deck.map((card) => card.id)).size, 16);
    assert.equal(new Set(deck.map((card) => card.pair)).size, 8);
    const counts = new Map();
    for (const card of deck) counts.set(card.pair, (counts.get(card.pair) ?? 0) + 1);
    assert.equal([...counts.values()].every((n) => n === 2), true);
  }
});

test("memory shuffle rejects invalid random sources rather than creating corrupt decks", () => {
  assert.throws(() => createMemoryDeck(null), TypeError);
  assert.throws(() => createMemoryDeck(() => 1), RangeError);
  assert.throws(() => createMemoryDeck(() => Number.NaN), RangeError);
});
