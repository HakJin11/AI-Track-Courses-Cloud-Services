import { useRef, type ReactNode } from 'react'
import type { Funding } from '../api'

/** 상단 탭 (선택 탭 진회색) [스크린샷] */
export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: readonly { key: T; label: string }[]
  value: T
  onChange: (key: T) => void
}) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  return (
    <div className="dsu-tabs" role="tablist" aria-label="화면 선택">
      {tabs.map((t, index) => (
        <button
          ref={(el) => { buttons.current[index] = el }}
          key={t.key}
          type="button"
          role="tab"
          aria-selected={t.key === value}
          tabIndex={t.key === value ? 0 : -1}
          className="dsu-tab"
          onClick={() => onChange(t.key)}
          onKeyDown={(event) => {
            let next = index
            if (event.key === 'ArrowRight') next = (index + 1) % tabs.length
            else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length
            else if (event.key === 'Home') next = 0
            else if (event.key === 'End') next = tabs.length - 1
            else return
            event.preventDefault()
            onChange(tabs[next].key)
            buttons.current[next]?.focus()
            buttons.current[next]?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
          }}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}

/** 파란 사각형 제목 + (Total : N) [스크린샷] */
export function SectionTitle({ children, total, sub }: { children: ReactNode; total?: number; sub?: ReactNode }) {
  return (
    <h2 className="dsu-title">
      <span>{children}</span>
      {total !== undefined && (
        <span className="total">
          ( Total : <b>{total}</b> )
        </span>
      )}
      {sub && <span className="sub">{sub}</span>}
    </h2>
  )
}

export function Notice({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`dsu-notice ${className}`}>{children}</div>
}

/** 형태: 신설 / 재개설 / 비교과 (서버가 구분한 값) */
export function KindText({ kind }: { kind: string }) {
  return <span className="kind-label">{kind}</span>
}

export function StatusText({ f }: { f: Pick<Funding, 'status' | 'status_label'> }) {
  return <span className={`status-label ${f.status === 'reached' ? 'reached' : ''}`}>{f.status_label}</span>
}

export function DDay({ f }: { f: Pick<Funding, 'd_day' | 'status'> }) {
  if (f.status === 'closed' || f.d_day === null) return <span className="text-[#999]">마감</span>
  return <span className={`whitespace-nowrap font-bold ${f.d_day <= 3 ? 'text-brand' : 'text-[#596775]'}`}>{f.d_day === 0 ? 'D-DAY' : `D-${f.d_day}`}</span>
}

export function CountText({ f }: { f: Pick<Funding, 'count' | 'goal'> }) {
  return (
    <span className="whitespace-nowrap">
      <b>{f.count}</b><span className="text-[#6a7580]"> / {f.goal}</span>
    </span>
  )
}

export function formLabel(f: Pick<Funding, 'form' | 'category'>): string {
  return f.category ? `${f.form} · ${f.category}` : f.form
}

export function fmtDate(iso: string | null): string {
  return iso ? iso.slice(0, 10).replaceAll('-', '.') : '-'
}
