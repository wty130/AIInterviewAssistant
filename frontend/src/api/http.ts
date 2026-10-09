/** Response envelope used by every backend endpoint: `{ code: 0, message, data }` on success. */
export interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

interface ApiErrorResponse {
  code?: number
  message?: string
  detail?: string | Array<{ msg?: string }>
}

/** Module-specific wording for failures, so each feature keeps its own error text. */
export interface ApiErrorMessages {
  /** Shown when the server sent no readable response at all. */
  unreachable: string
  /** Shown when the server responded without a usable message. */
  fallback: string
}

export interface FileDownload {
  blob: Blob
  filename: string
}

/** Fetch a JSON endpoint and return its `data`, throwing an Error with a readable message on failure. */
export async function requestJson<T>(url: string, init: RequestInit | undefined, messages: ApiErrorMessages): Promise<T> {
  const response = await fetch(url, init)
  const body = (await response.json().catch(() => null)) as ApiResponse<T> | ApiErrorResponse | null

  if (!response.ok || !body || body.code !== 0 || !('data' in body)) {
    throw new Error(resolveErrorMessage(body, messages))
  }
  return body.data
}

export function postJson<T>(url: string, payload: unknown, messages: ApiErrorMessages, method = 'POST'): Promise<T> {
  return requestJson<T>(
    url,
    {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
    messages,
  )
}

/** Fetch a file endpoint; the filename comes from Content-Disposition when present. */
export async function downloadFile(url: string, defaultFilename: string, messages: ApiErrorMessages): Promise<FileDownload> {
  const response = await fetch(url)
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as ApiErrorResponse | null
    throw new Error(resolveErrorMessage(body, messages))
  }
  return {
    blob: await response.blob(),
    filename: resolveDownloadFilename(response.headers.get('content-disposition'), defaultFilename),
  }
}

/** Trigger a browser download for a fetched file. */
export function saveFile({ blob, filename }: FileDownload): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 0)
}

export function resolveErrorMessage(body: ApiResponse<unknown> | ApiErrorResponse | null, messages: ApiErrorMessages): string {
  if (!body) {
    return messages.unreachable
  }
  if (body.message) {
    return body.message
  }

  const detail = 'detail' in body ? body.detail : undefined
  if (typeof detail === 'string') {
    return detail
  }
  return detail?.find((item) => item.msg)?.msg || messages.fallback
}

function resolveDownloadFilename(contentDisposition: string | null, defaultFilename: string): string {
  if (!contentDisposition) {
    return defaultFilename
  }

  const encodedMatch = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i)
  if (encodedMatch?.[1]) {
    try {
      return decodeURIComponent(encodedMatch[1])
    } catch {
      return encodedMatch[1]
    }
  }

  return contentDisposition.match(/filename="([^"]+)"/i)?.[1] || defaultFilename
}
