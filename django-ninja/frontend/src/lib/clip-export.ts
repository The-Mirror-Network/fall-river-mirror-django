export async function exportFacebookMp4(blobs: Blob[]): Promise<Blob> {
  if (!blobs.length) {
    throw new Error("Could not convert the clip");
  }
  const body = new FormData();
  blobs.forEach((blob, index) => {
    body.append("files", blob, `clip-${index}.webm`);
  });
  const response = await fetch("/api/clips/facebook-mp4", {
    method: "POST",
    credentials: "same-origin",
    body,
  });
  if (!response.ok) {
    throw new Error("Could not convert the clip");
  }
  const mp4 = await response.blob();
  if (!mp4.size) {
    throw new Error("Could not convert the clip");
  }
  return new Blob([mp4], { type: "video/mp4" });
}
