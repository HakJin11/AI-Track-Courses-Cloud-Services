import { confirmDialog } from './ConfirmDialog'
import { DsuLogo } from './DsuLogo'
import { useEffect, useRef, useState } from 'react'
import type { Account } from '../api'
import { useSession } from '../session'

const ROLE_LABEL = { student: '학생', professor: '교수', admin: '관리자' } as const

function accountLine(a: Account): string {
  if (a.role === 'student') return `${a.department} ${a.grade}학년`
  if (a.role === 'professor') return `${a.department} 교수`
  return '학교 측 관리자'
}

/** 상단 헤더: 로고 · 학기 제목 · 가상 사용자 정보 · (로그아웃 자리에) 가상 계정 선택 [스크린샷] */
export function Header() {
  const { info, user, selectUser, resetDemo } = useSession()
  const [open, setOpen] = useState(false)
  // 오래 쉬었다 돌아와 자동으로 초기화됐으면 화면을 열자마자 알려 준다
  const [toast, setToast] = useState<string | null>(info.auto_reset ? (info.message ?? null) : null)
  const [busy, setBusy] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', esc)
    }
  }, [open])

  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 5000)
    return () => clearTimeout(t)
  }, [toast])

  const onReset = async () => {
    if (!(await confirmDialog({ title: '데모 초기화', body: '이 브라우저의 시연 데이터를 처음 상태로 되돌릴까요?\n(다른 방문자의 화면에는 영향이 없습니다)', okLabel: '초기화' }))) return
    setBusy(true)
    try {
      setToast(await resetDemo())
      setOpen(false)
    } catch (e) {
      setToast((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <header className="dsu-header fixed inset-x-0 top-0 z-30 bg-white">
      <div className="dsu-header-inner">
        <DsuLogo className="h-[30px] w-auto shrink-0 sm:h-[36px]" />
        <span className="mx-1 hidden h-[30px] w-px shrink-0 bg-[#ccc] sm:block" />
        <h1 className="m-0 min-w-0 break-keep text-[12px] font-extrabold leading-[1.25] tracking-[-0.01em] sm:ml-1 sm:truncate sm:text-[18px]">
          {info.site_title}
        </h1>

        <div className="relative ml-auto flex shrink-0 items-center" ref={boxRef}>
          <div className="mr-4 hidden items-center whitespace-nowrap text-[15px] font-bold xl:flex">
            <span>
              {user.name}
              {user.student_no && `(${user.student_no})`}
            </span>
            <span className="mx-3 h-[11px] w-px bg-[#bbb]" />
            <span>{user.role === 'student' ? `${user.grade}학년` : ROLE_LABEL[user.role]}</span>
            {user.role === 'student' && (
              <>
                <span className="mx-3 h-[11px] w-px bg-[#bbb]" />
                <span>최대신청 가능학점 :</span>
                <span className="ml-2 text-[17px] font-extrabold text-total">{user.max_credits}학점</span>
                <span className="ml-2 text-[9px] text-[#999]">▼</span>
              </>
            )}
          </div>
          <span className="mr-2 hidden max-w-[110px] truncate text-[13px] font-bold sm:inline xl:hidden">{user.name}</span>
          <button
            type="button"
            aria-haspopup="menu"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className="dsu-btn line account-trigger"
          >
            {/* 휴대폰에서는 헤더에 사용자 정보 자리가 없어 버튼 안에 지금 계정을 함께 적는다 */}
            <span className="account-now sm:hidden">
              {user.name}
              {user.role === 'student' ? ` · ${user.grade}학년` : ''}
            </span>
            <span>가상 계정 선택</span>
          </button>

          {open && (
            <div
              role="menu"
              className="account-menu absolute right-0 top-[46px] z-40 w-[360px] max-w-[92vw] border border-line bg-white shadow-lg"
            >
              <p className="border-b border-line bg-panel px-3 py-2 text-[12px] leading-[1.5] text-[#555]">
                {/* 좁은 화면에서는 헤더에 사용자 정보가 다 안 들어가므로 여기에 보여 준다 */}
                <span className="mb-1 block text-[13px] font-bold text-ink xl:hidden">
                  현재 계정: {user.name}
                  {user.student_no && `(${user.student_no})`} · {accountLine(user)}
                  {user.role === 'student' && ` · 최대신청 가능학점 ${user.max_credits}학점`}
                </span>
                로그인 없이 써 볼 수 있는 <b>가상 계정</b>입니다. 실제 학생·교직원 정보가 아닙니다.
              </p>
              <ul className="m-0 list-none overflow-y-auto p-0">
                {/* 교수 계정은 고르는 목록에 두지 않는다. 희망 교수 후보는 그대로 보이고, 교수용 화면·API는 남겨 둔다 [결정 12.11] */}
                {info.accounts
                  .filter((a) => a.role !== 'professor')
                  .map((a) => (
                  <li key={a.id}>
                    <button
                      type="button"
                      role="menuitemradio"
                      aria-checked={a.id === user.id}
                      onClick={() => {
                        selectUser(a.id)
                        setOpen(false)
                      }}
                      className={`block w-full border-b border-line px-3 py-[7px] text-left hover:bg-[#f3f9fa] ${
                        a.id === user.id ? 'bg-sel' : 'bg-white'
                      }`}
                    >
                      <span className="font-bold">
                        {a.name}
                        {a.student_no && `(${a.student_no})`}
                      </span>
                      <span className="block text-[12px] text-[#666]">
                        {accountLine(a)}
                        {a.note && ` · ${a.note}`}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="flex items-center justify-between gap-2 px-3 py-2">
                <span className="text-[12px] leading-[1.4] text-[#666]">내 화면의 시연 데이터만 처음 상태로</span>
                <button type="button" className="dsu-btn plain" onClick={onReset} disabled={busy}>
                  데모 초기화
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
      {toast && (
        <div
          role="status"
          className="fixed left-1/2 top-[64px] z-50 -translate-x-1/2 rounded-[2px] bg-tab px-4 py-2 text-[13px] font-bold text-white shadow-lg"
        >
          {toast}
        </div>
      )}
    </header>
  )
}
