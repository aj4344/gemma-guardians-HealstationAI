import axios, { AxiosError } from 'axios'
import { afterEach, beforeEach } from 'vitest'

// Replaces the network under axios (the real client, interceptors and error handling stay in play). `handler`
// receives the request config and returns { status, data, headers }; the returned array lists every request seen.
export function stubAxios() {
  const calls = []
  let handler = () => ({ status: 200, data: {} })
  const original = axios.defaults.adapter

  beforeEach(() => {
    calls.length = 0
    handler = () => ({ status: 200, data: {} })
    axios.defaults.adapter = async (config) => {
      calls.push(config)
      const reply = await handler(config)
      const status = reply.status ?? 200
      const response = { data: reply.data, status, statusText: '', headers: reply.headers || {}, config, request: {} }
      if (!config.validateStatus || config.validateStatus(status)) return response
      throw new AxiosError(`status ${status}`, 'ERR_BAD_REQUEST', config, {}, response)
    }
  })
  afterEach(() => {
    axios.defaults.adapter = original
  })

  return {
    calls,
    answer: (next) => {
      handler = next
    },
    last: () => calls[calls.length - 1],
  }
}

// A server error in the envelope the API uses.
export const envelope = (status, code, message_localized, extra = {}) => ({
  status,
  data: { error: { code, message_localized, retryable: false, ...extra }, request_id: 'r1' },
})

export const bodyOf = (config) => (typeof config.data === 'string' ? JSON.parse(config.data) : config.data)
