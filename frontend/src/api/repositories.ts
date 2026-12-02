export interface UploadedRepository {
  project_id: string
  snapshot_id: string
}

export interface DirectoryNode {
  kind: 'directory'
  name: string
  path: string
  children: TreeNode[]
}

export interface FileNode {
  kind: 'file'
  name: string
  path: string
  file_id: string
  status: 'available' | 'skipped'
  skip_reason: string | null
  parse_warning: string | null
}

export type TreeNode = DirectoryNode | FileNode

export interface RepositoryTree {
  tree: TreeNode[]
  available_count: number
  skipped_count: number
}

export interface SearchHit {
  chunk_id: string
  file_id: string
  path: string
  symbol: string | null
  start_line: number
  end_line: number
}

export interface FileExcerpt {
  file_id: string
  path: string
  start_line: number
  total_lines: number
  text: string
}

async function requestJson<T>(url: string, options: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, options)
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('Не удалось связаться с сервером.')
  }

  if (!response.ok) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null)
    if (typeof body?.detail === 'string') throw new Error(body.detail)
    throw new Error(`Сервер отклонил запрос (HTTP ${response.status}).`)
  }

  return response.json().catch(() => {
    throw new Error('Сервер вернул ответ в неожиданном формате.')
  })
}

export function uploadRepository(name: string, file: File, signal: AbortSignal) {
  const params = new URLSearchParams({ name })
  return requestJson<UploadedRepository>(`/api/projects?${params}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/zip' },
    body: file,
    signal,
  })
}

export function readTree(snapshotId: string, signal: AbortSignal) {
  return requestJson<RepositoryTree>(`/api/snapshots/${snapshotId}/tree`, { signal })
}

export function searchRepository(snapshotId: string, query: string, signal: AbortSignal) {
  const params = new URLSearchParams({ q: query })
  return requestJson<{ results: SearchHit[] }>(`/api/snapshots/${snapshotId}/search?${params}`, { signal })
}

export function readFile(snapshotId: string, fileId: string, signal: AbortSignal) {
  return requestJson<FileExcerpt>(`/api/snapshots/${snapshotId}/files/${fileId}`, { signal })
}
