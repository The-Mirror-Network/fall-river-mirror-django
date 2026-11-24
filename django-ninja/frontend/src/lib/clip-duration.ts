export function durationFromMetadata(duration: number): number {
  return Number.isFinite(duration) && duration > 0 ? duration : 0;
}

export function readClipDuration(blob: Blob): Promise<number> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(blob);
    const video = document.createElement("video");
    video.preload = "metadata";
    const finish = (value: number) => {
      URL.revokeObjectURL(url);
      resolve(durationFromMetadata(value));
    };
    video.addEventListener(
      "error",
      () => {
        finish(0);
      },
      { once: true }
    );
    video.addEventListener(
      "loadedmetadata",
      () => {
        const known = durationFromMetadata(video.duration);
        if (known) {
          finish(known);
          return;
        }
        // MediaRecorder WebM often reports Infinity until a seek lands.
        const onSeeked = () => {
          window.clearTimeout(timer);
          finish(video.duration);
        };
        const timer = window.setTimeout(() => finish(0), 2000);
        video.addEventListener("seeked", onSeeked, { once: true });
        video.addEventListener("timeupdate", onSeeked, { once: true });
        try {
          video.currentTime = 1e9;
        } catch {
          window.clearTimeout(timer);
          finish(0);
        }
      },
      { once: true }
    );
    video.src = url;
  });
}
