export interface CameraScanPreset {
  readonly id: "identify" | "read-text" | "explain";
  readonly label: string;
  readonly question: string;
}
export const CAMERA_SCAN_PRESETS: readonly CameraScanPreset[];
