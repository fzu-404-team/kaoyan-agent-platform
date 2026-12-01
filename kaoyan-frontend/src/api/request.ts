import axios, { type AxiosInstance } from 'axios'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import router from '@/router'

declare module 'axios' {
  interface InternalAxiosRequestConfig { sessionToken?: string }
  // 后台探测类请求（如首页确认上次批次是否还在进行）设为 true：失败不弹提示，由调用方自行处理。
  // 401/403 仍按原逻辑处理。默认不设置，行为与原来一致。
  interface AxiosRequestConfig { silentError?: boolean }
}

const request: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 55000
})

// Shared by Axios requests and Bearer-authenticated fetch streams.
export function handleAuthFailure(status: number | undefined, token: string) {
  if (token !== useUserStore().token) throw new axios.CanceledError('账号已切换，忽略旧请求')
  if (status === 401) {
    useUserStore().clearSession()
    void router.push('/login')
    ElMessage.error('登录已过期，请重新登录')
    return true
  }
  if (status === 403) { ElMessage.error('无权访问'); return true }
  return false
}

request.interceptors.request.use((config) => {
  const userStore = useUserStore()
  config.sessionToken = userStore.token
  if (userStore.token) {
    config.headers.Authorization = `Bearer ${userStore.token}`
  }
  return config
})

request.interceptors.response.use(
  (response) => {
    if (response.config.sessionToken !== useUserStore().token) {
      return Promise.reject(new axios.CanceledError('账号已切换，忽略旧请求'))
    }
    if (response.config.responseType === 'blob') return response.data
    const res = response.data
    if (res.code === 0) {
      return res.data
    }
    if (!response.config.silentError) ElMessage.error(res.message || '请求失败')
    return Promise.reject(new Error(res.message || 'Error'))
  },
  async (error) => {
    if (error.config && error.config.sessionToken !== useUserStore().token) {
      return Promise.reject(new axios.CanceledError('账号已切换，忽略旧请求'))
    }
    if (axios.isCancel(error)) return Promise.reject(error)
    if (error.response?.data instanceof Blob && error.response.data.type.includes('json')) {
      try {
        const body: unknown = JSON.parse(await error.response.data.text())
        if (body && typeof body === 'object' && 'message' in body && typeof body.message === 'string') {
          error.response.data = { message: body.message }
        }
      } catch { /* Keep the existing generic failure message for malformed error bodies. */ }
      if (error.config?.sessionToken !== useUserStore().token) {
        return Promise.reject(new axios.CanceledError('账号已切换，忽略旧请求'))
      }
    }
    const status = error.response?.status
    if (handleAuthFailure(status, error.config?.sessionToken ?? useUserStore().token)) {
      return Promise.reject(error)
    } else if (error.config?.silentError) {
      return Promise.reject(error)
    } else if (error.code === 'ECONNABORTED') {
      ElMessage.error(error.config?.url?.startsWith('/schools/')
        ? '院校信息加载超时，请重试'
        : '等待超时，任务可能仍在处理，请先查看任务记录，避免重复提交')
    } else {
      ElMessage.error(error.response?.data?.message || '网络异常')
    }
    return Promise.reject(error)
  }
)

export default request
