import { useEffect, useRef, useState } from 'react'

type Ask = { title: string; body: string; okLabel: string; danger: boolean; check?: string; resolve: (ok: boolean) => void }

let open: ((ask: Ask) => void) | null = null

/**
 * 확인 창: 브라우저 기본 창 대신 사이트 모양(예비수강 안내와 같은 틀)으로 묻는다 [스크린샷 02] [설계]
 * `if (!(await confirmDialog({...}))) return` 처럼 쓴다. 화면에 <ConfirmHost />가 없으면 기본 창으로 묻는다.
 */
export function confirmDialog(opts: {
  title: string
  body: string
  okLabel?: string
  danger?: boolean
  /** 꼭 체크해야 확인 버튼이 켜지는 문구 (예: 수강 의사 확인) */
  check?: string
}): Promise<boolean> {
  return new Promise((resolve) => {
    if (!open) {
      resolve(window.confirm(opts.body))
      return
    }
    open({ title: opts.title, body: opts.body, okLabel: opts.okLabel ?? '확인', danger: opts.danger ?? false, check: opts.check, resolve })
  })
}

export function ConfirmHost() {
  const [ask, setAsk] = useState<Ask | null>(null)
  const [checked, setChecked] = useState(false)
  const okButton = useRef<HTMLButtonElement>(null)
  const cancelButton = useRef<HTMLButtonElement>(null)
  const current = useRef<Ask | null>(null)
  useEffect(() => {
    // 창이 열린 채 또 물으면 앞의 물음은 '닫기'로 끝낸다 (기다리는 쪽이 멈추지 않게)
    open = (next) => {
      current.current?.resolve(false)
      current.current = next
      setChecked(false)
      setAsk(next)
    }
    return () => {
      open = null
    }
  }, [])
  const close = (ok: boolean) => {
    ask?.resolve(ok)
    current.current = null
    setAsk(null)
  }
  useEffect(() => {
    if (!ask) return
    // 되돌리기 어려운 일(취소·신고)은 '닫기'에 먼저 초점을 둔다: Enter를 잘못 눌러도 실행되지 않는다
    ;(ask.danger ? cancelButton : okButton).current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ask])
  if (!ask) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 px-4" onClick={() => close(false)}>
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby="confirm-body"
        className="w-full max-w-[420px] border border-[#ccc] border-t-[3px] border-t-brand bg-white shadow-[0_6px_24px_rgba(0,0,0,0.3)]"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="confirm-title" className="dsu-title !mt-0 px-[18px] pt-[16px]">
          <span>{ask.title}</span>
        </h2>
        <div id="confirm-body" className="dsu-notice mx-[18px] mt-[10px] whitespace-pre-line">
          {ask.body}
        </div>
        {ask.check && (
          <label className="mx-[18px] mt-[10px] flex cursor-pointer items-start gap-2 font-bold" data-testid="confirm-check-label">
            <input type="checkbox" className="mt-[3px] h-[16px] w-[16px] shrink-0" checked={checked} data-testid="confirm-check" onChange={(e) => setChecked(e.target.checked)} />
            <span>{ask.check}</span>
          </label>
        )}
        <div className="flex justify-center gap-2 px-[18px] py-[14px]">
          <button ref={cancelButton} type="button" className="dsu-btn plain lg" data-testid="confirm-cancel" onClick={() => close(false)}>
            닫기
          </button>
          <button ref={okButton} type="button" className={`dsu-btn lg ${ask.danger ? 'red' : 'dark'}`} data-testid="confirm-ok" disabled={Boolean(ask.check) && !checked} onClick={() => close(true)}>
            {ask.okLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
