export interface CameraTrack { stop(): void }
export interface CameraStream { getTracks(): CameraTrack[] }
export interface CameraPreview { srcObject: unknown }
export function releaseCameraStream(stream: CameraStream | null, video: CameraPreview | null): void;

export function attachCameraStream(stream: CameraStream, video: CameraPreview | null, isCancelled: () => boolean): boolean;
