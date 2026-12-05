// Shrink phone photos before upload so they stay small in the database.
async function decode(file: File): Promise<ImageBitmap | HTMLImageElement> {
  try {
    return await createImageBitmap(file)
  } catch {
    // older iPhones: let the browser's <img> decode it (handles HEIC photos from the library)
    const url = URL.createObjectURL(file)
    try {
      const img = new Image()
      img.src = url
      await img.decode()
      return img
    } finally {
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  }
}

export async function shrink(file: File, max = 900, quality = 0.82): Promise<Blob> {
  const img = await decode(file)
  const scale = Math.min(1, max / Math.max(img.width, img.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(img.width * scale)
  canvas.height = Math.round(img.height * scale)
  canvas.getContext('2d')!.drawImage(img, 0, 0, canvas.width, canvas.height)
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('Could not read the picture'))), 'image/jpeg', quality))
}

export async function uploadForm(url: string, fd: FormData, method = 'POST') {
  const res = await fetch(url, { method, body: fd, credentials: 'same-origin' })
  if (!res.ok) {
    let msg = 'Upload failed'
    try { msg = (await res.json()).detail ?? msg } catch { /* not json */ }
    throw new Error(msg)
  }
  return res.json()
}

// Receipts need more detail than item photos so the text stays readable.
export async function uploadReceipt(file: File, transactionId?: number, note?: string) {
  const fd = new FormData()
  fd.append('file', await shrink(file, 1800, 0.85), 'receipt.jpg')
  if (transactionId) fd.append('transaction_id', String(transactionId))
  if (note) fd.append('note', note)
  return uploadForm('/api/receipts', fd)
}
