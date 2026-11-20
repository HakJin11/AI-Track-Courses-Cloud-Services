import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type Advisory, type BlockDetail, type Finding } from '../api'

/** 입력 중 실시간 검사: 서버 규칙으로 걸리는 부분을 미리 알려 준다 (제재는 세지 않는다) [결정] */
export function useLiveCheck(text: string): Finding[] {
  const [findings, setFindings] = useState<Finding[]>([])
  useEffect(() => {
    const trimmed = text.trim()
    if (trimmed.length < 2) {
      setFindings([])
      return
    }
    let alive = true
    const timer = setTimeout(() => {
      api
        .checkText(text)
        .then((res) => alive && setFindings(res.findings))
        .catch(() => alive && setFindings([]))
    }, 350)
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [text])
  return findings
}

export function LiveFindings({ findings }: { findings: Finding[] }) {
  if (findings.length === 0) return null
  return (
    <p role="alert" className="m-0 mt-[5px] text-[13px] text-warn">
      ※ 보낼 수 없는 부분:{' '}
      {findings.map((f, i) => (
        <span key={`${f.start}-${i}`}>
          {i > 0 && ', '}
          <mark className="bg-[#ffe3e7] px-[3px] font-bold text-warn">{f.text}</mark>
          <span className="text-[12px]"> ({f.category})</span>
        </span>
      ))}
      . 이대로 보내면 차단되고 위반으로 기록됩니다.
    </p>
  )
}

/** 안내가 뜨면 화면에 보이게 스크롤한다 (긴 양식 아래쪽에 떠서 못 보는 일이 없게) */
function useReveal<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  useEffect(() => {
    ref.current?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [])
  return ref
}

function fmtRemaining(seconds: number): string {
  if (seconds >= 3600) return `${Math.floor(seconds / 3600)}시간 ${Math.ceil((seconds % 3600) / 60)}분`
  if (seconds >= 60) return `${Math.ceil(seconds / 60)}분`
  return `${seconds}초`
}

/** 서버가 글을 막았을 때: 어느 부분 때문인지, 경고·제한 상태, 대기 시간, 오탐 신고 */
export function BlockNotice({ detail, message }: { detail: BlockDetail | null; message: string }) {
  const [fp, setFp] = useState<string | null>(null)
  const ref = useReveal<HTMLDivElement>()
  return (
    <div ref={ref} role="alert" className="mt-[8px] border border-[#f0b4bd] bg-[#fff1f3] px-3 py-[9px] text-warn">
      <p className="m-0 font-bold">{message}</p>
      {detail?.findings && detail.findings.length > 0 && (
        <p className="m-0 mt-1 text-[13px]">
          걸린 부분:{' '}
          {detail.findings.map((f, i) => (
            <span key={i}>
              {i > 0 && ', '}
              <mark className="bg-[#ffd9df] px-[3px] font-bold text-warn">{f.text}</mark> ({f.category})
            </span>
          ))}
        </p>
      )}
      {detail?.sanction?.notice && <p className="m-0 mt-1 text-[13px]">{detail.sanction.notice}</p>}
      {detail?.restricted && detail.sanction && (
        <p className="m-0 mt-1 text-[13px]">남은 제한 시간: 약 {fmtRemaining(detail.sanction.remaining_seconds)}</p>
      )}
      {detail?.log_id && (
        <p className="m-0 mt-[6px] text-[13px] text-[#555]">
          {fp ?? (
            <>
              정상적인 문장인데 막혔나요?{' '}
              <button
                type="button"
                className="dsu-btn plain !h-[22px] !px-2 !text-[12px]"
                onClick={() =>
                  api
                    .reportFalsePositive(detail.log_id!)
                    .then((r) => setFp(r.message))
                    .catch((e: Error) => setFp(e.message))
                }
              >
                오탐 신고
              </button>
            </>
          )}
        </p>
      )}
    </div>
  )
}

/** AI 문맥 점검 결과: 차단이 아니라 이유를 보여 주고 고치도록 권한다 [기획서 ④] */
export function AdvisoryBox({
  advisory,
  sendLabel,
  busy,
  onEdit,
  onSendAnyway,
}: {
  advisory: Advisory
  sendLabel: string
  busy: boolean
  onEdit: () => void
  onSendAnyway: () => void
}) {
  const ref = useReveal<HTMLDivElement>()
  return (
    <div ref={ref} role="alert" className="mt-[8px] border border-[#e6c97a] bg-[#fff9e6] px-3 py-[9px]">
      <p className="m-0 font-bold text-[#8a5a00]">AI 표현 점검: {advisory.type}으로 보입니다.</p>
      <p className="m-0 mt-1 text-[13px]">이유: {advisory.reason}</p>
      <p className="m-0 mt-1 text-[13px]">수정 권고: {advisory.suggestion}</p>
      <div className="mt-[8px] flex flex-wrap gap-2">
        <button type="button" className="dsu-btn dark" onClick={onEdit}>
          고쳐 쓰기
        </button>
        <button type="button" className="dsu-btn plain" onClick={onSendAnyway} disabled={busy}>
          {sendLabel}
        </button>
      </div>
    </div>
  )
}

export function errorParts(e: unknown): { message: string; detail: BlockDetail | null } {
  if (e instanceof ApiError) return { message: e.message, detail: e.detail }
  return { message: (e as Error).message ?? '요청을 처리하지 못했습니다.', detail: null }
}
