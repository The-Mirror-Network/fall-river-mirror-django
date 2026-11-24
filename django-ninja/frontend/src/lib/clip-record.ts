/** Tab capture for a meeting clip. Cross-origin YouTube iframes cannot be read
 * directly; getDisplayMedia records the tab (and the embed) after the user shares it.
 */

export type SavedClip = {
  blob: Blob;
  duration: number;
};

export type ClipSession = {
  stop: () => Promise<SavedClip | null>;
};

type CropTargetCtor = {
  fromElement: (element: Element) => Promise<unknown>;
};

type CroppableTrack = MediaStreamTrack & {
  cropTo?: (target: unknown) => Promise<void>;
};

function cropTargetApi(): CropTargetCtor | null {
  const ctor = (window as unknown as { CropTarget?: CropTargetCtor }).CropTarget;
  return ctor ?? null;
}

function pickMimeType(): string {
  if (typeof MediaRecorder === "undefined") return "";
  const types = [
    "video/webm;codecs=vp9,opus",
    "video/webm;codecs=vp8,opus",
    "video/webm",
    "video/mp4",
  ];
  return types.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

export function clipFilename(title: string, type: string): string {
  const base =
    (title || "meeting-clip")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 48) || "meeting-clip";
  const ext = type.includes("mp4") ? "mp4" : "webm";
  return `${base}.${ext}`;
}

export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export function clipFile(blob: Blob, filename: string): File {
  return new File([blob], filename, { type: blob.type || "video/webm" });
}

export function canShareClipFile(blob: Blob, filename: string): boolean {
  if (!navigator.share || !navigator.canShare) return false;
  return navigator.canShare({ files: [clipFile(blob, filename)] });
}

export async function shareClip(opts: {
  blob: Blob;
  filename: string;
  title: string;
}): Promise<void> {
  const file = clipFile(opts.blob, opts.filename);
  if (!navigator.share || !navigator.canShare?.({ files: [file] })) {
    throw new Error("This browser cannot share a video file");
  }
  await navigator.share({ files: [file], title: opts.title, text: opts.title });
}

export async function startTabClip(
  cropEl?: HTMLElement | null
): Promise<ClipSession> {
  if (!navigator.mediaDevices?.getDisplayMedia || typeof MediaRecorder === "undefined") {
    throw new Error("This browser cannot record a meeting clip.");
  }

  const stream = await navigator.mediaDevices.getDisplayMedia({
    video: { displaySurface: "browser", frameRate: 30 },
    audio: true,
    preferCurrentTab: true,
    selfBrowserSurface: "include",
    systemAudio: "include",
    monitorTypeSurfaces: "exclude",
    surfaceSwitching: "exclude",
  } as DisplayMediaStreamOptions);

  const [videoTrack] = stream.getVideoTracks() as CroppableTrack[];
  const CropTarget = cropTargetApi();
  if (cropEl && videoTrack?.cropTo && CropTarget) {
    try {
      const target = await CropTarget.fromElement(cropEl);
      await videoTrack.cropTo(target);
    } catch {
      /* record the shared surface without a crop */
    }
  }

  const mimeType = pickMimeType();
  const recorder = new MediaRecorder(
    stream,
    mimeType ? { mimeType, videoBitsPerSecond: 2_500_000 } : undefined
  );
  const chunks: BlobPart[] = [];
  recorder.addEventListener("dataavailable", (event) => {
    if (event.data.size) chunks.push(event.data);
  });

  const startedAt = performance.now();
  let finished: Promise<SavedClip | null> | null = null;
  const complete = () => {
    if (finished) return finished;
    finished = new Promise((resolve) => {
      recorder.addEventListener(
        "stop",
        () => {
          stream.getTracks().forEach((track) => track.stop());
          if (!chunks.length) {
            resolve(null);
            return;
          }
          resolve({
            blob: new Blob(chunks, {
              type: recorder.mimeType || mimeType || "video/webm",
            }),
            duration: Math.max(0.1, (performance.now() - startedAt) / 1000),
          });
        },
        { once: true }
      );
    });
    if (recorder.state !== "inactive") recorder.stop();
    return finished;
  };

  videoTrack?.addEventListener("ended", () => {
    void complete();
  });

  recorder.start(250);
  return { stop: complete };
}
