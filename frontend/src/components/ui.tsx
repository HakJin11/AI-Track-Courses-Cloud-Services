import type { ReactNode } from 'react'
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
  return (
    <div className="dsu-tabs" role="tablist">
      {tabs.map((t) => (
        <button
          key={t.key}
          type="button"
          role="tab"
          aria-selected={t.key === value}
          className="dsu-tab"
          onClick={() => onChange(t.key)}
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

const KIND_COLOR: Record<string, string> = { 신설: 'text-point', 재개설: 'text-[#7a4bb5]', 비교과: 'text-[#0d8a72]' }

/** 형태: 신설 / 재개설 / 비교과 (서버가 구분한 값) */
export function KindText({ kind }: { kind: string }) {
  return <span className={`whitespace-nowrap font-bold ${KIND_COLOR[kind] ?? ''}`}>{kind}</span>
}

export function StatusText({ f }: { f: Pick<Funding, 'status' | 'status_label'> }) {
  const color = f.status === 'recruiting' ? 'text-[#2b9a2b]' : f.status === 'reached' ? 'text-point' : 'text-[#999]'
  return <span className={`whitespace-nowrap font-bold ${color}`}>{f.status_label}</span>
}

export function DDay({ f }: { f: Pick<Funding, 'd_day' | 'status'> }) {
  if (f.status === 'closed' || f.d_day === null) return <span className="text-[#999]">마감</span>
  return <span className="whitespace-nowrap font-bold text-brand">{f.d_day === 0 ? 'D-DAY' : `D-${f.d_day}`}</span>
}

export function CountText({ f }: { f: Pick<Funding, 'count' | 'goal'> }) {
  return (
    <span className="whitespace-nowrap">
      <b className={f.count >= f.goal ? 'text-point' : ''}>{f.count}</b> / {f.goal}
    </span>
  )
}

export function formLabel(f: Pick<Funding, 'form' | 'category'>): string {
  return f.category ? `${f.form} · ${f.category}` : f.form
}

export function fmtDate(iso: string | null): string {
  return iso ? iso.slice(0, 10).replaceAll('-', '.') : '-'
}
