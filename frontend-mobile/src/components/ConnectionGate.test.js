// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { createApp, nextTick, h } from 'vue'

const { mockLogin, mockResume, mockNormalize } = vi.hoisted(() => ({
  mockLogin: vi.fn(),
  mockResume: vi.fn(),
  mockNormalize: vi.fn()
}))

vi.mock('../services/mobileClient.js', () => ({
  normalizeServerUrl: (value) => mockNormalize(value),
  login: (...args) => mockLogin(...args),
  resumeSession: (...args) => mockResume(...args)
}))

import ConnectionGate, { classifyAuthError, classifyServerError, isInsecureHttpUrl } from './ConnectionGate.vue'

const flush = async () => {
  await nextTick()
  await new Promise((resolve) => setTimeout(resolve, 0))
  await nextTick()
}

const setInput = (el, value) => {
  el.value = value
  el.dispatchEvent(new Event('input', { bubbles: true }))
}

const submitForm = (el) => {
  el.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
}

function mountGate(props = {}) {
  const el = document.createElement('div')
  document.body.appendChild(el)
  const events = { authenticated: [], 'server-change': [] }
  const app = createApp({
    render() {
      return h(ConnectionGate, {
        ...props,
        onAuthenticated: (data) => events.authenticated.push(data),
        onServerChange: (url) => events['server-change'].push(url)
      })
    }
  })
  app.mount(el)
  return {
    el,
    app,
    events,
    unmount: () => {
      app.unmount()
      el.remove()
    }
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  mockNormalize.mockImplementation((raw) => {
    const s = String(raw || '').trim()
    if (!s) return ''
    if (/^ftp:|^file:|user:pass|\/api\//i.test(s)) {
      throw new Error('仅支持 http/https 服务器地址')
    }
    return /^https?:\/\//i.test(s) ? s.replace(/\/+$/, '') : `https://${s}`
  })
  document.body.innerHTML = ''
})

describe('纯逻辑辅助', () => {
  it('401/403 归类为凭据错误', () => {
    expect(classifyAuthError({ status: 401 }).kind).toBe('credentials')
    expect(classifyAuthError({ status: 403 }).kind).toBe('credentials')
    expect(classifyAuthError({ code: 'AUTH_FAILED' }).kind).toBe('credentials')
    expect(classifyAuthError({ message: '401 Unauthorized' }).kind).toBe('credentials')
  })

  it('连接/证书/超时归类为网络错误', () => {
    expect(classifyAuthError({ code: 'NETWORK_ERROR' }).kind).toBe('network')
    expect(classifyAuthError({ message: 'fetch failed' }).kind).toBe('network')
    expect(classifyAuthError({ message: 'certificate has expired' }).kind).toBe('network')
    expect(classifyAuthError({ message: 'ETIMEDOUT' }).kind).toBe('network')
    expect(classifyAuthError({ message: '网络请求失败，请检查网络连接' }).kind).toBe('network')
  })

  it('其余错误回退为未知错误并保留原始信息', () => {
    const result = classifyAuthError({ message: 'boom' })
    expect(result.kind).toBe('unknown')
    expect(result.message).toBe('boom')
    expect(classifyAuthError({}).message).toBe('登录失败，请稍后重试')
  })

  it('识别明文 HTTP 地址', () => {
    expect(isInsecureHttpUrl('http://mail.example.com')).toBe(true)
    expect(isInsecureHttpUrl('https://mail.example.com')).toBe(false)
    expect(isInsecureHttpUrl('')).toBe(false)
  })

  it('服务器地址错误优先保留 service 具体提示', () => {
    expect(classifyServerError({ message: '仅支持 http/https 服务器地址' })).toBe(
      '仅支持 http/https 服务器地址'
    )
    expect(classifyServerError({})).toContain('格式不正确')
  })
})

describe('ConnectionGate 服务器配置与登录', () => {
  it('首次配置：无 initialServer 时先展示服务器地址输入', async () => {
    const gate = mountGate()
    await flush()

    const serverInput = gate.el.querySelector('#pg-server')
    expect(serverInput).toBeTruthy()
    expect(gate.el.querySelector('#pg-password')).toBeFalsy()

    setInput(serverInput, 'mail.example.com')
    submitForm(gate.el)
    await flush()

    expect(gate.events['server-change']).toEqual(['https://mail.example.com'])
    expect(gate.el.querySelector('#pg-username')).toBeTruthy()
    expect(gate.el.querySelector('#pg-password')).toBeTruthy()
    gate.unmount()
  })

  it('非法地址：校验失败停留服务器步骤并显示具体错误，不触发 server-change', async () => {
    const gate = mountGate()
    await flush()

    const serverInput = gate.el.querySelector('#pg-server')
    setInput(serverInput, 'ftp://bad.example.com')
    // 失焦不规范化非法地址，保留原值
    serverInput.dispatchEvent(new Event('blur'))
    await flush()
    expect(serverInput.value).toBe('ftp://bad.example.com')
    expect(gate.el.querySelector('button[type="submit"]').disabled).toBe(false)

    submitForm(gate.el)
    await flush()

    // 仍停留在服务器步骤，未进入登录表单
    expect(gate.el.querySelector('#pg-server')).toBeTruthy()
    expect(gate.el.querySelector('#pg-password')).toBeFalsy()
    const errorNode = gate.el.querySelector('#pg-server-error')
    expect(errorNode).toBeTruthy()
    expect(errorNode.textContent).toContain('仅支持 http/https')
    expect(gate.events['server-change']).toHaveLength(0)
    gate.unmount()
  })

  it('登录成功：login 后 resumeSession，emit authenticated 并携带会话数据', async () => {
    mockLogin.mockResolvedValue({
      serverUrl: 'https://mail.example.com',
      data: { id: 1, username: 'alice' }
    })
    mockResume.mockResolvedValue({ id: 1, name: 'Alice', email: 'alice@mail.example.com' })

    const gate = mountGate({ initialServer: 'mail.example.com' })
    await flush()

    expect(gate.el.querySelector('#pg-server')).toBeFalsy()
    setInput(gate.el.querySelector('#pg-username'), 'alice')
    setInput(gate.el.querySelector('#pg-password'), 'secret')

    submitForm(gate.el)
    await flush()

    expect(mockLogin).toHaveBeenCalledWith({
      serverUrl: 'https://mail.example.com',
      username: 'alice',
      password: 'secret',
      remember: true
    })
    expect(mockResume).toHaveBeenCalledWith('https://mail.example.com')
    expect(gate.events.authenticated).toEqual([{ id: 1, name: 'Alice', email: 'alice@mail.example.com' }])
    gate.unmount()
  })

  it('登录失败：保留表单与用户名，展示凭据错误，不触发 authenticated', async () => {
    mockLogin.mockRejectedValue({ status: 401, message: 'Unauthorized' })

    const gate = mountGate({ initialServer: 'mail.example.com' })
    await flush()

    setInput(gate.el.querySelector('#pg-username'), 'alice')
    setInput(gate.el.querySelector('#pg-password'), 'secret')
    submitForm(gate.el)
    await flush()

    const errorNode = gate.el.querySelector('#pg-login-error')
    expect(errorNode).toBeTruthy()
    expect(errorNode.textContent).toContain('用户名或密码错误')
    // 表单仍停留在登录步骤，用户名保留
    expect(gate.el.querySelector('#pg-password')).toBeTruthy()
    expect(gate.el.querySelector('#pg-username').value).toBe('alice')
    // 密码已清空，不在本机保留
    expect(gate.el.querySelector('#pg-password').value).toBe('')
    expect(gate.events.authenticated).toHaveLength(0)
    gate.unmount()
  })

  it('更换服务器：返回地址输入，确认新地址后 emit server-change 并切换到新服务器登录', async () => {
    const gate = mountGate({ initialServer: 'mail.example.com' })
    await flush()

    const switchBtn = [...gate.el.querySelectorAll('button')].find((b) =>
      b.textContent.includes('更换服务器')
    )
    expect(switchBtn).toBeTruthy()
    switchBtn.click()
    await flush()

    expect(gate.el.querySelector('#pg-server')).toBeTruthy()
    setInput(gate.el.querySelector('#pg-server'), 'mail2.example.com')
    submitForm(gate.el)
    await flush()

    expect(gate.events['server-change']).toEqual(['https://mail2.example.com'])
    expect(gate.el.textContent).toContain('mail2.example.com')
    expect(gate.el.querySelector('#pg-password')).toBeTruthy()
    gate.unmount()
  })

  it('离线状态：禁用登录提交并提示离线', async () => {
    const gate = mountGate({ initialServer: 'mail.example.com', online: false })
    await flush()

    const submitBtn = gate.el.querySelector('form button[type="submit"]')
    expect(submitBtn.disabled).toBe(true)
    expect(gate.el.textContent).toContain('离线')
    gate.unmount()
  })

  it('明文 HTTP 地址展示不安全提示', async () => {
    const gate = mountGate({ initialServer: 'http://mail.example.com' })
    await flush()

    expect(gate.el.textContent).toContain('未加密的 HTTP 地址')
    gate.unmount()
  })

  it('resumeError 传入时在登录表单展示恢复失败原因', async () => {
    const gate = mountGate({ initialServer: 'mail.example.com', resumeError: '会话已过期' })
    await flush()

    const errorNode = gate.el.querySelector('#pg-login-error')
    expect(errorNode).toBeTruthy()
    expect(errorNode.textContent).toContain('会话已过期')
    gate.unmount()
  })
})
