export const MAX_IMAGE_EDGE = 1920;
export const MAX_IMAGE_BYTES = 1.5 * 1024 * 1024;

function supportedOutput(file: File) {
  if (file.type === "image/png") return "image/webp";
  if (file.type === "image/webp") return "image/webp";
  return "image/jpeg";
}

function canvasBlob(canvas: HTMLCanvasElement, type: string, quality: number): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("Image encoding failed")), type, quality);
  });
}

async function decode(file: File): Promise<HTMLImageElement> {
  const url = URL.createObjectURL(file);
  const image = new Image();
  image.decoding = "async";
  await new Promise<void>((resolve, reject) => {
    image.onload = () => resolve();
    image.onerror = () => reject(new Error("The selected photo could not be decoded."));
    image.src = url;
  }).finally(() => URL.revokeObjectURL(url));
  return image;
}

export async function prepareImage(file: File): Promise<File> {
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
    throw new Error("Choose a JPEG, PNG or WebP image.");
  }
  const image = await decode(file);
  const naturalWidth = image.naturalWidth;
  const naturalHeight = image.naturalHeight;
  if (!naturalWidth || !naturalHeight) throw new Error("The selected photo is invalid.");

  let scale = Math.min(1, MAX_IMAGE_EDGE / Math.max(naturalWidth, naturalHeight));
  let outputType = supportedOutput(file);
  if (outputType === "image/webp" && !document.createElement("canvas").toDataURL("image/webp").startsWith("data:image/webp")) {
    outputType = file.type === "image/png" ? "image/png" : "image/jpeg";
  }

  for (let attempt = 0; attempt < 8; attempt++) {
    const width = Math.max(1, Math.round(naturalWidth * scale));
    const height = Math.max(1, Math.round(naturalHeight * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Photo processing is not supported by this browser.");
    context.fillStyle = "#fff";
    context.fillRect(0, 0, width, height);
    context.drawImage(image, 0, 0, width, height);
    const quality = outputType === "image/png" ? 1 : Math.max(0.72, 0.9 - attempt * 0.06);
    const blob = await canvasBlob(canvas, outputType, quality);
    if (blob.size <= MAX_IMAGE_BYTES || attempt === 7) {
      const extension = outputType === "image/png" ? "png" : outputType === "image/webp" ? "webp" : "jpg";
      return new File([blob], file.name.replace(/\.[^.]+$/, "") + "." + extension, { type: outputType });
    }
    scale *= 0.85;
  }
  throw new Error("Photo could not be compressed sufficiently.");
}
