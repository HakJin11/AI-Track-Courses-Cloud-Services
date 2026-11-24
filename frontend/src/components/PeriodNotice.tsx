import { useEffect, useRef } from 'react'

/** 예비수강 · 수강신청: 화면을 옮기지 않고 "지금은 ○○ 기간이 아닙니다"만 띄운다. 확인하면 보던 화면 그대로 [결정] [스크린샷 02] */
export function PeriodNotice({ menu, onClose }: { menu: string; onClose: () => void }) {
  const button = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    button.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 px-4" onClick={onClose}>
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="period-title"
        aria-describedby="period-body"
        className="w-full max-w-[420px] border border-[#ccc] border-t-[3px] border-t-brand bg-white shadow-[0_6px_24px_rgba(0,0,0,0.3)]"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="period-title" className="dsu-title !mt-0 px-[18px] pt-[16px]">
          <span>{menu} 일정</span>
        </h2>
        <div id="period-body" className="dsu-notice mx-[18px] mt-[10px]">
          지금은 <b>{menu} 기간이 아닙니다.</b>
          <br />
          <br />※ 확인을 누르면 보던 화면으로 돌아갑니다.
        </div>
        <div className="px-[18px] py-[14px] text-center">
          <button ref={button} type="button" className="dsu-btn dark lg" onClick={onClose}>
            확인
          </button>
        </div>
      </div>
    </div>
  )
}
