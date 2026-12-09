export const API_BASE = import.meta.env.VITE_STAGING === '1'
  ? ''
  : import.meta.env.VITE_API_BASE_URL || 'https://food-eng-treasurer-bot.onrender.com'
const TOKEN_KEY = 'treasurer_auth_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY)
}

// Thrown when the backend rejects the current token so callers can send the user
// back to the login screen instead of showing a generic connection error.
export class AuthError extends Error {}

export async function apiFetch(path, options = {}) {
  const token = getToken()
  const headers = { ...(options.headers || {}) }
  if (token) headers['Authorization'] = `Bearer ${token}`

  const response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  if (response.status === 401) {
    clearToken()
    throw new AuthError('Unauthorized')
  }
  return response
}

export async function login(password) {
  const response = await fetch(`${API_BASE}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password }),
  })
  if (!response.ok) {
    const errData = await response.json().catch(() => ({}))
    throw new Error(errData.detail || 'เข้าสู่ระบบไม่สำเร็จ')
  }
  const data = await response.json()
  setToken(data.token)
  return data.token
}
