export type Mark = "X" | "O";
export type Board = (Mark | null)[];
export type GameResult = Mark | "draw" | null;
export interface MemoryCard { id: string; pair: number; symbol: string }
export const EMPTY_BOARD: readonly null[];
export function winner(board: Board): GameResult;
export function legalMoves(board: Board): number[];
export function placeMark(board: Board, index: number, mark: Mark): Board;
export function chooseAiMove(board: Board, ai?: Mark): number | null;
export function createMemoryDeck(random?: () => number): MemoryCard[];
