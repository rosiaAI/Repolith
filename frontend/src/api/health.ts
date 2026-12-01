export async function checkHealth(): Promise<boolean> {
  const response = await fetch('/api/health')
  if (!response.ok) return false

  const health: unknown = await response.json()
  return typeof health === 'object' && health !== null && 'status' in health
    && health.status === 'ok'
}
