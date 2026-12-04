/** Stop every camera track and detach the stream from its preview element. */
export function releaseCameraStream(stream, video) {
  if (stream && typeof stream.getTracks === "function") {
    for (const track of stream.getTracks()) {
      try { track.stop(); } catch { /* release the remaining tracks even if one fails */ }
    }
  }
  if (video && video.srcObject === stream) video.srcObject = null;
}

/** Attach a newly granted stream only while its requesting camera panel is still active. */
export function attachCameraStream(stream, video, isCancelled) {
  if (!video || isCancelled()) {
    releaseCameraStream(stream, video);
    return false;
  }
  video.srcObject = stream;
  return true;
}
