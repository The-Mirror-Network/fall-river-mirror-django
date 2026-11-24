export type StitchClip = {
  blob: Blob;
  duration: number;
};

function pickMime(audio: boolean): string {
  if (typeof MediaRecorder === "undefined") return "";
  const types = audio
    ? ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"]
    : ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];
  return types.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

export function containRect(
  srcW: number,
  srcH: number,
  dstW: number,
  dstH: number
): { x: number; y: number; w: number; h: number } {
  const scale = Math.min(dstW / Math.max(srcW, 1), dstH / Math.max(srcH, 1));
  const w = srcW * scale;
  const h = srcH * scale;
  return { x: (dstW - w) / 2, y: (dstH - h) / 2, w, h };
}

function loadVideo(blob: Blob): Promise<HTMLVideoElement> {
  return new Promise((resolve, reject) => {
    const video = document.createElement("video");
    video.playsInline = true;
    video.preload = "auto";
    video.muted = true;
    video.src = URL.createObjectURL(blob);
    video.addEventListener("loadeddata", () => resolve(video), { once: true });
    video.addEventListener("error", () => reject(new Error("Could not read a clip")), {
      once: true,
    });
  });
}

function playThrough(
  video: HTMLVideoElement,
  seconds: number,
  onFrame: () => void
): Promise<void> {
  return new Promise((resolve, reject) => {
    const limit = seconds > 0 ? seconds : Number.POSITIVE_INFINITY;
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      video.pause();
      resolve();
    };
    const tick = () => {
      if (done) return;
      if (video.ended || video.currentTime >= limit - 0.04) {
        finish();
        return;
      }
      onFrame();
      if ("requestVideoFrameCallback" in video) {
        video.requestVideoFrameCallback(tick);
      } else {
        requestAnimationFrame(tick);
      }
    };
    video.addEventListener("ended", finish, { once: true });
    video.addEventListener("error", () => {
      if (!done) reject(new Error("A clip failed while combining"));
    }, { once: true });
    video.currentTime = 0;
    const start = () => {
      video.play().then(tick).catch(() => {
        video.muted = true;
        video.play().then(tick).catch(reject);
      });
    };
    start();
  });
}

export async function stitchClips(
  clips: StitchClip[],
  onStatus?: (message: string) => void
): Promise<Blob> {
  if (clips.length < 2) {
    throw new Error("Need at least two clips to combine");
  }
  if (typeof MediaRecorder === "undefined") {
    throw new Error("This browser cannot combine clips");
  }

  const videos = await Promise.all(clips.map((clip) => loadVideo(clip.blob)));
  const width = 1280;
  const height = 720;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Could not combine those clips");

  const canvasStream = canvas.captureStream(30);
  const mimeType = pickMime(false);
  const recorder = new MediaRecorder(
    canvasStream,
    mimeType ? { mimeType, videoBitsPerSecond: 2_500_000 } : undefined
  );
  const chunks: BlobPart[] = [];
  recorder.addEventListener("dataavailable", (event) => {
    if (event.data.size) chunks.push(event.data);
  });
  recorder.start(250);

  try {
    for (let i = 0; i < videos.length; i += 1) {
      const video = videos[i];
      onStatus?.(`Combining clip ${i + 1} of ${videos.length}…`);
      await playThrough(video, clips[i].duration, () => {
        ctx.fillStyle = "#000";
        ctx.fillRect(0, 0, width, height);
        const box = containRect(
          video.videoWidth || width,
          video.videoHeight || height,
          width,
          height
        );
        ctx.drawImage(video, box.x, box.y, box.w, box.h);
      });
    }
  } finally {
    videos.forEach((video) => {
      URL.revokeObjectURL(video.src);
      video.removeAttribute("src");
      video.load();
    });
  }

  const blob = await new Promise<Blob>((resolve, reject) => {
    recorder.addEventListener(
      "stop",
      () => {
        canvasStream.getTracks().forEach((track) => track.stop());
        if (!chunks.length) {
          reject(new Error("Could not combine those clips"));
          return;
        }
        resolve(
          new Blob(chunks, {
            type: recorder.mimeType || mimeType || "video/webm",
          })
        );
      },
      { once: true }
    );
    recorder.stop();
  });
  return blob;
}
