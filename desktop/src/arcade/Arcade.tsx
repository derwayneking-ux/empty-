import { useEffect, useRef, useState } from "react";
import { chooseAiMove, createMemoryDeck, placeMark, winner } from "./logic.mjs";
import type { Board, MemoryCard } from "./logic.mjs";
import "./arcade.css";

type GameId = "tic-tac-toe" | "memory";

export function Arcade() {
  const [game, setGame] = useState<GameId>("tic-tac-toe");
  const [board, setBoard] = useState<Board>(() => Array(9).fill(null));
  const [thinking, setThinking] = useState(false);
  const [score, setScore] = useState({ you: 0, atlas: 0, draws: 0 });
  const aiTimer = useRef<number | null>(null);
  const countedRound = useRef(false);
  const result = winner(board);

  const [deck, setDeck] = useState<MemoryCard[]>(() => createMemoryDeck());
  const [revealed, setRevealed] = useState<string[]>([]);
  const [matched, setMatched] = useState<Set<number>>(() => new Set());
  const [moves, setMoves] = useState(0);
  const [locked, setLocked] = useState(false);
  const hideTimer = useRef<number | null>(null);

  useEffect(() => {
    if (!result || countedRound.current) return;
    countedRound.current = true;
    setScore((current) => result === "X"
      ? { ...current, you: current.you + 1 }
      : result === "O"
        ? { ...current, atlas: current.atlas + 1 }
        : { ...current, draws: current.draws + 1 });
  }, [result]);

  useEffect(() => () => {
    if (aiTimer.current !== null) window.clearTimeout(aiTimer.current);
    if (hideTimer.current !== null) window.clearTimeout(hideTimer.current);
  }, []);

  function resetTicTacToe(resetScore = false) {
    if (aiTimer.current !== null) window.clearTimeout(aiTimer.current);
    aiTimer.current = null;
    countedRound.current = false;
    setThinking(false);
    setBoard(Array(9).fill(null));
    if (resetScore) setScore({ you: 0, atlas: 0, draws: 0 });
  }

  function chooseCell(index: number) {
    if (thinking || result || board[index] !== null) return;
    const afterHuman = placeMark(board, index, "X");
    setBoard(afterHuman);
    if (winner(afterHuman)) return;
    setThinking(true);
    aiTimer.current = window.setTimeout(() => {
      setBoard((current) => {
        const move = chooseAiMove(current, "O");
        return move === null ? current : placeMark(current, move, "O");
      });
      setThinking(false);
      aiTimer.current = null;
    }, 300);
  }

  function resetMemory() {
    if (hideTimer.current !== null) window.clearTimeout(hideTimer.current);
    hideTimer.current = null;
    setDeck(createMemoryDeck());
    setRevealed([]);
    setMatched(new Set());
    setMoves(0);
    setLocked(false);
  }

  function revealCard(card: MemoryCard) {
    if (locked || matched.has(card.pair) || revealed.includes(card.id) || revealed.length >= 2) return;
    const next = [...revealed, card.id];
    setRevealed(next);
    if (next.length !== 2) return;
    setMoves((count) => count + 1);
    const first = deck.find((item) => item.id === next[0]);
    if (first?.pair === card.pair) {
      setMatched((current) => new Set(current).add(card.pair));
      setRevealed([]);
      return;
    }
    setLocked(true);
    hideTimer.current = window.setTimeout(() => {
      setRevealed([]);
      setLocked(false);
      hideTimer.current = null;
    }, 850);
  }

  const memoryWon = matched.size === 8;
  const status = result === "X" ? "You beat Atlas." : result === "O" ? "Atlas wins this round." : result === "draw" ? "A draw. Well played." : thinking ? "Atlas is choosing a move…" : "Your turn. You are X.";

  return (
    <div className="page arcade-page">
      <header className="arcade-heading">
        <div>
          <p className="eyebrow">ATLAS // RECREATION</p>
          <h1>Arcade</h1>
          <p className="muted">Play with Atlas or take a quiet break. These games work offline and keep their activity on this device.</p>
        </div>
        <span className="arcade-local"><span className="dot ok" /> LOCAL PLAY</span>
      </header>

      <div className="arcade-tabs" role="tablist" aria-label="Choose a game">
        <button type="button" role="tab" aria-selected={game === "tic-tac-toe"} className={game === "tic-tac-toe" ? "selected" : ""} onClick={() => setGame("tic-tac-toe")}>Tic-tac-toe</button>
        <button type="button" role="tab" aria-selected={game === "memory"} className={game === "memory" ? "selected" : ""} onClick={() => setGame("memory")}>Memory match</button>
      </div>

      {game === "tic-tac-toe" ? (
        <section className="arcade-layout" aria-label="Tic-tac-toe against Atlas">
          <div className="panel glass arcade-game-panel">
            <div className="row spread arcade-game-title">
              <div><h2>Challenge Atlas</h2><p className="muted small">You play X. Atlas plays O and thinks several moves ahead.</p></div>
              <span className="arcade-chip">PERFECT PLAY</span>
            </div>
            <div className="ttt-board" role="group" aria-label="Tic-tac-toe board">
              {board.map((mark, index) => (
                <button
                  key={index}
                  type="button"
                  className={`ttt-cell ${mark === "X" ? "mark-x" : mark === "O" ? "mark-o" : ""}`}
                  aria-label={`Row ${Math.floor(index / 3) + 1}, column ${(index % 3) + 1}${mark ? `, ${mark}` : ", empty"}`}
                  disabled={!!mark || !!result || thinking}
                  onClick={() => chooseCell(index)}
                >{mark ?? ""}</button>
              ))}
            </div>
            <div className="arcade-status" aria-live="polite">{status}</div>
            <div className="row spread arcade-actions">
              <button type="button" className="btn primary" onClick={() => resetTicTacToe()}>New round</button>
              <button type="button" className="btn" onClick={() => resetTicTacToe(true)}>Reset score</button>
            </div>
          </div>
          <aside className="panel glass arcade-score-panel">
            <h3>Scoreboard</h3>
            <div className="score-line"><span>You <b>X</b></span><strong>{score.you}</strong></div>
            <div className="score-line"><span>Atlas <b>O</b></span><strong>{score.atlas}</strong></div>
            <div className="score-line"><span>Draws</span><strong>{score.draws}</strong></div>
            <p className="muted small arcade-footnote">Atlas uses a complete game-tree search. With perfect play from both sides, the best possible result is a draw.</p>
          </aside>
        </section>
      ) : (
        <section className="arcade-layout" aria-label="Memory match game">
          <div className="panel glass arcade-game-panel">
            <div className="row spread arcade-game-title">
              <div><h2>Memory match</h2><p className="muted small">Find all eight matching pairs. Fewer moves is better.</p></div>
              <span className="arcade-chip">8 PAIRS</span>
            </div>
            <div className="memory-board" role="group" aria-label="Sixteen memory cards">
              {deck.map((card) => {
                const faceUp = revealed.includes(card.id) || matched.has(card.pair);
                return <button key={card.id} type="button" className={`memory-card ${faceUp ? "face-up" : ""} ${matched.has(card.pair) ? "matched" : ""}`} aria-label={faceUp ? `Card ${card.symbol}${matched.has(card.pair) ? ", matched" : ""}` : "Reveal a card"} aria-pressed={faceUp} disabled={locked || matched.has(card.pair) || faceUp || memoryWon} onClick={() => revealCard(card)}>{faceUp ? card.symbol : "?"}</button>;
              })}
            </div>
            <div className="arcade-status" aria-live="polite">{memoryWon ? `You found every pair in ${moves} moves. Nice work.` : `${matched.size} of 8 pairs found · ${moves} moves`}</div>
            <div className="row spread arcade-actions"><button type="button" className="btn primary" onClick={resetMemory}>Shuffle and restart</button><span className="muted small">No timer. Play at your pace.</span></div>
          </div>
          <aside className="panel glass arcade-score-panel">
            <h3>How to play</h3>
            <p className="muted small">Choose any two cards. If their symbols match, they stay revealed. If they do not, they turn face down again.</p>
            <div className="memory-stat"><strong>{matched.size}/8</strong><span>pairs collected</span></div>
            <div className="memory-stat"><strong>{moves}</strong><span>moves made</span></div>
          </aside>
        </section>
      )}
      <p className="muted small arcade-disclaimer">Arcade is an offline mini-game area. It does not control other games or automate online matches.</p>
    </div>
  );
}
