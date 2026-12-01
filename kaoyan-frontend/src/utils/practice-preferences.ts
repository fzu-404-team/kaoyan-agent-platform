/**
 * 刷题的本机偏好：上次的练习设置、上次开始的练习批次。
 *
 * 只作界面便利（默认填写、首页“接着上次做”），不是正式记录：
 * 进度、草稿和判分一律以服务端为准，换设备或清除浏览器数据后只是不再预填。
 * 按账号分开存储，切换账号不会串用；读写失败（隐私模式等）时静默退回默认值。
 */

export type PracticeSource = 'NORMAL' | 'WRONG' | 'FAVORITE'

export interface PracticeConfig {
  subject: string
  difficulty: string
  count: number
  source: PracticeSource
}

export interface LastSession {
  sessionId: string
  title: string
  startedAt: string
}

const CONFIG_KEY = 'kaoyan.practice.lastConfig.v1'
const SESSION_KEY = 'kaoyan.practice.lastSession.v1'
const SUBJECTS = ['数据结构', '操作系统', '计算机网络', '计算机组成原理']
const DIFFICULTIES = ['EASY', 'MEDIUM', 'HARD']
const SOURCES: PracticeSource[] = ['NORMAL', 'WRONG', 'FAVORITE']

function key(base: string, account: string | number | undefined): string {
  return `${base}:${account ?? 'anonymous'}`
}

function readJson(storageKey: string): unknown {
  try {
    return JSON.parse(localStorage.getItem(storageKey) || 'null')
  } catch {
    return null
  }
}

function writeJson(storageKey: string, value: unknown): void {
  try {
    localStorage.setItem(storageKey, JSON.stringify(value))
  } catch {
    // 存储不可用时不影响刷题，只是下次不预填
  }
}

/** 读取本账号上次的练习设置；字段不合法时返回 null，避免把脏数据填进表单。 */
export function loadLastConfig(account: string | number | undefined): PracticeConfig | null {
  const raw = readJson(key(CONFIG_KEY, account)) as Partial<PracticeConfig> | null
  if (!raw || typeof raw !== 'object') return null
  const count = Number(raw.count)
  if (!SUBJECTS.includes(String(raw.subject))) return null
  if (!DIFFICULTIES.includes(String(raw.difficulty))) return null
  if (!SOURCES.includes(raw.source as PracticeSource)) return null
  if (!Number.isInteger(count) || count < 1 || count > 50) return null
  return { subject: String(raw.subject), difficulty: String(raw.difficulty), count, source: raw.source as PracticeSource }
}

/** 开始练习成功后记下本次设置，作为下次的默认填写。 */
export function saveLastConfig(account: string | number | undefined, config: PracticeConfig): void {
  writeJson(key(CONFIG_KEY, account), { subject: config.subject, difficulty: config.difficulty, count: config.count, source: config.source })
}

/** 读取本账号上次开始的练习批次（只含批次号和标题，状态需向服务端确认）。 */
export function loadLastSession(account: string | number | undefined): LastSession | null {
  const raw = readJson(key(SESSION_KEY, account)) as Partial<LastSession> | null
  if (!raw || typeof raw.sessionId !== 'string' || !/^[\w-]{1,64}$/.test(raw.sessionId)) return null
  return { sessionId: raw.sessionId, title: String(raw.title || '练习'), startedAt: String(raw.startedAt || '') }
}

export function saveLastSession(account: string | number | undefined, session: LastSession): void {
  writeJson(key(SESSION_KEY, account), session)
}

export function clearLastSession(account: string | number | undefined): void {
  try {
    localStorage.removeItem(key(SESSION_KEY, account))
  } catch {
    // 忽略
  }
}
