import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, setApiUser, type Account, type SessionInfo } from './api'

// 로그인 없는 데모: 상단에서 고른 가상 계정을 브라우저에 기억해 두고 요청마다 같이 보낸다.
const STORAGE_KEY = 'dsu-demo-user'
let sessionRequest: Promise<SessionInfo> | null = null

interface SessionState {
  info: SessionInfo
  user: Account
  version: number // 계정 변경·초기화·신청 때 올라간다 → 화면들이 다시 불러온다
  selectUser: (id: number) => void
  resetDemo: () => Promise<string>
  bump: () => void
}

const Ctx = createContext<SessionState | null>(null)

export function useSession(): SessionState {
  const value = useContext(Ctx)
  if (!value) throw new Error('SessionProvider 밖에서 사용됨')
  return value
}

function readStoredUser(): number | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? Number(raw) : null
  } catch {
    return null
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [info, setInfo] = useState<SessionInfo | null>(null)
  const [userId, setUserId] = useState<number | null>(null)
  const [version, setVersion] = useState(0)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // 처음 한 번만 부른다 (동시에 두 번 부르면 방문자 세션이 두 개 만들어진다)
    sessionRequest ??= api.session()
    sessionRequest
      .then((data) => {
        const stored = readStoredUser()
        // 예전에 교수 계정을 골라 둔 브라우저는 기본 학생 계정으로 돌린다 (교수 계정은 목록에서 뺐다) [결정 12.11]
        const id = data.accounts.some((a) => a.id === stored && a.role !== 'professor') ? stored! : data.default_user_id
        setApiUser(id)
        setUserId(id)
        setInfo(data)
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  const selectUser = useCallback((id: number) => {
    setApiUser(id)
    setUserId(id)
    setVersion((v) => v + 1)
    try {
      localStorage.setItem(STORAGE_KEY, String(id))
    } catch {
      /* 저장이 막혀 있어도 이번 화면에서는 동작한다 */
    }
  }, [])

  const resetDemo = useCallback(async () => {
    const data = await api.reset()
    setInfo(data)
    setVersion((v) => v + 1)
    return data.message ?? '시연 데이터를 처음 상태로 되돌렸습니다.'
  }, [])

  const bump = useCallback(() => setVersion((v) => v + 1), [])

  const value = useMemo(() => {
    if (!info || userId == null) return null
    const user = info.accounts.find((a) => a.id === userId) ?? info.accounts[0]
    return { info, user, version, selectUser, resetDemo, bump }
  }, [info, userId, version, selectUser, resetDemo, bump])

  if (error) {
    return (
      <div className="p-6">
        <div className="dsu-notice">
          {error}
          <br />
          서버가 켜져 있는지 확인한 뒤 새로고침해 주세요.
        </div>
      </div>
    )
  }
  if (!value) return <div className="p-6 text-[#666]">불러오는 중입니다…</div>
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
