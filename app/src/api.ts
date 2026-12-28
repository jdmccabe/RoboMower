export async function api<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/${path}`, {
    method: body === undefined ? 'GET' : 'POST', headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store', signal: AbortSignal.timeout(path==='simulation/run'?180000:path === 'commands' ? 135000 : path==='firmware-inventory/read'?125000:path==='firmware-preflight/read'?140000:path.startsWith('native-settings/operator-setting')?130000:path.startsWith('native-settings/spot-sensitivity')?105000:['native-telemetry/read','native-telemetry/wheel-study','map-locations/read','epos-status/read','start-requirements/read','native-health/read','native-settings/read','native-security/read','diagnostics/capture'].includes(path) ? 85000 : 45000),
  })
  const result = await response.json()
  if (response.status===401&&result.code==='phone_session_required') window.location.replace('/pair')
  if (!response.ok) throw new Error(result.detail || 'The PC service could not complete this request.')
  return result as T
}
