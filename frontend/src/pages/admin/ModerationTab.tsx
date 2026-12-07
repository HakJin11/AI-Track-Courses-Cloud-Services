import { useEffect, useState } from 'react'
import { api, type ModerationBoard, type PersonInfo, type SanctionState } from '../../api'
import { Notice, SectionTitle } from '../../components/ui'
import { useSession } from '../../session'

function stateText(s: SanctionState): string {
  if (!s.restricted) return s.violations > 0 ? `경고 ${s.violations}회` : '-'
  const m = Math.ceil(s.remaining_seconds / 60)
  return `제한 중 · 약 ${m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60}분` : `${m}분`} 남음`
}

const REPORT_STATUS: Record<string, string> = { open: '확인 필요', restricted: '발신자 제한함', dismissed: '문제없음' }

/** 신고된 메시지의 발신자·개설자 (가상 계정): 이름 + 학번, 아래 줄에 학과·학년 */
function Person({ p }: { p: PersonInfo }) {
  const sub = p.role === 'professor' ? '교수' : [p.department, p.grade ? `${p.grade}학년` : null].filter(Boolean).join(' · ')
  return (
    <>
      <b>{p.name}</b>
      {p.student_no && <span className="ml-1">{p.student_no}</span>}
      {sub && <span className="block text-[12px] text-[#666]">{sub}</span>}
    </>
  )
}

/**
 * 관리자: 신고 처리 [기획서 ③ 신고 처리]
 * 원문은 신고된 메시지와 서버가 차단한 글만 보인다. 신고된 메시지는 누가 누구에게 보냈는지 바로 보이고,
 * 처리 내역을 엑셀로 내려받는다 [결정 12.8]. 차단 기록·제재 목록의 발신자는 익명 표시로만 다룬다.
 */
export function ModerationTab() {
  const { version } = useSession()
  const [board, setBoard] = useState<ModerationBoard | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [allowWord, setAllowWord] = useState<Record<number, string>>({})
  const [tick, setTick] = useState(0)

  useEffect(() => {
    let alive = true
    api
      .moderationBoard()
      .then((b) => alive && setBoard(b))
      .catch((e: Error) => alive && setNotice(e.message))
    return () => {
      alive = false
    }
  }, [version, tick])

  const run = async (action: () => Promise<{ message: string }>) => {
    try {
      setNotice((await action()).message)
    } catch (e) {
      setNotice((e as Error).message)
    }
    setTick((t) => t + 1)
  }

  const rules = board?.rules
  return (
    <div>
      {notice && (
        <p role="status" className="m-0 mt-[11px] border border-[#b9d7ef] bg-[#eef6fd] px-3 py-[8px] font-bold text-[#1d5f9f]">
          {notice}
        </p>
      )}

      <SectionTitle total={board?.reports.length ?? 0}>신고된 메시지</SectionTitle>
      <div className="mb-[6px] flex flex-wrap items-center justify-end gap-2">
        <span className="mr-auto text-[12px] text-[#777]">
          ※ 신고된 메시지만 발신자(보낸 사람)와 받은 사람(개설자)을 보여 줍니다. '문제없음'으로 닫으면 발신자를 다시 가립니다. 모두 가상
          계정입니다.
        </span>
        <button
          type="button"
          className="dsu-btn dark"
          data-testid="reports-excel"
          onClick={async () => {
            try {
              setNotice(`엑셀을 내려받았습니다: ${await api.downloadReportsExcel()}`)
            } catch (e) {
              setNotice((e as Error).message)
            }
          }}
        >
          신고 처리 내역 엑셀 다운로드
        </button>
      </div>
      <div className="dsu-table-wrap">
        <table className="dsu-table min-w-[1080px]">
          <thead>
            <tr>
              <th>펀딩명</th>
              <th>신고된 원문</th>
              <th>사유</th>
              <th>발신자 (보낸 사람)</th>
              <th>받은 사람 (개설자)</th>
              <th>발신자 상태</th>
              <th>처리</th>
            </tr>
          </thead>
          <tbody>
            {board?.reports.map((r) => (
              <tr key={r.id}>
                <td className="whitespace-nowrap">{r.funding_title}</td>
                <td className="left">
                  {r.body}
                  {r.ai_flag && <span className="ml-1 text-[12px] text-[#8a5a00]">(AI 수정 권고를 받고도 보냄)</span>}
                </td>
                <td className="whitespace-nowrap">{r.reason}</td>
                <td className="whitespace-nowrap" data-testid="report-sender">
                  {r.sender_info ? <Person p={r.sender_info} /> : <span className="text-[#999]">가림 (문제없음 처리)</span>}
                </td>
                <td className="whitespace-nowrap" data-testid="report-receiver">
                  <Person p={r.receiver_info} />
                </td>
                <td className="whitespace-nowrap">{stateText(r.sender_state)}</td>
                <td className="whitespace-nowrap">
                  {r.status === 'open' ? (
                    <span className="inline-flex gap-1">
                      <button type="button" className="dsu-btn line" onClick={() => run(() => api.reportAction(r.id, 'restrict', 60))}>
                        1시간 제한
                      </button>
                      <button type="button" className="dsu-btn plain" onClick={() => run(() => api.reportAction(r.id, 'dismiss'))}>
                        문제없음
                      </button>
                    </span>
                  ) : (
                    <span className="text-[#777]">{REPORT_STATUS[r.status] ?? r.status}</span>
                  )}
                </td>
              </tr>
            ))}
            {board && board.reports.length === 0 && (
              <tr>
                <td colSpan={7} className="!py-4 text-[#596775]">
                  신고된 메시지가 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <SectionTitle total={board?.sanctions.length ?? 0}>자동 제재 현황</SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table min-w-[640px]">
          <thead>
            <tr>
              <th>발신자</th>
              <th>누적 위반</th>
              <th>상태</th>
              <th>관리자 확인 대상</th>
              <th>조치</th>
            </tr>
          </thead>
          <tbody>
            {board?.sanctions.map((s) => (
              <tr key={s.id}>
                <td>{s.sender}</td>
                <td>{s.violations}회</td>
                <td>{stateText(s)}</td>
                <td>{s.needs_admin ? <b className="text-brand">확인 필요</b> : '-'}</td>
                <td className="whitespace-nowrap">
                  <span className="inline-flex gap-1">
                    <button type="button" className="dsu-btn plain" onClick={() => run(() => api.sanctionAction(s.id, 'release'))}>
                      제한 해제
                    </button>
                    <button type="button" className="dsu-btn line" onClick={() => run(() => api.sanctionAction(s.id, 'extend', 60))}>
                      1시간 연장
                    </button>
                  </span>
                </td>
              </tr>
            ))}
            {board && board.sanctions.length === 0 && (
              <tr>
                <td colSpan={5} className="!py-4 text-[#596775]">
                  제재 중인 발신자가 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {rules && (
        <p className="m-0 mt-[7px] text-[12px] text-[#777]">
          ※ 금칙어·개인정보로 차단될 때마다 위반 1회. {rules.warn_limit}회 누적되면 {rules.short_minutes}분, {rules.admin_limit}회 누적되면{' '}
          {rules.long_minutes}분 동안 메시지를 보낼 수 없고 관리자 확인 대상이 됩니다. 도배는 잠시 기다리게만 합니다.
        </p>
      )}

      <SectionTitle total={board?.blocked.length ?? 0}>서버가 차단한 글 · AI 권고 기록</SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table min-w-[900px]">
          <thead>
            <tr>
              <th>분류</th>
              <th>대상</th>
              <th>차단된 원문</th>
              <th>걸린 부분</th>
              <th>발신자</th>
              <th>오탐 신고</th>
            </tr>
          </thead>
          <tbody>
            {board?.blocked.map((b) => (
              <tr key={b.id}>
                <td className="whitespace-nowrap font-bold">{b.category}</td>
                <td className="whitespace-nowrap">{b.target}</td>
                <td className="left">
                  {b.body || <span className="text-[#999]">(도배로 대기 처리 — 원문은 보관하지 않습니다)</span>}
                  {b.category === 'AI 권고' && <span className="ml-1 text-[12px] text-[#8a5a00]">(권고를 받고도 게시함)</span>}
                </td>
                <td className="whitespace-nowrap text-warn">{b.matched.join(', ') || '-'}</td>
                <td className="whitespace-nowrap">{b.sender}</td>
                <td className="whitespace-nowrap">
                  {b.fp_status === 'open' ? (
                    <span className="inline-flex items-center gap-1">
                      <input
                        className="dsu-input w-[110px]"
                        placeholder="예외 단어"
                        aria-label="예외 단어"
                        value={allowWord[b.id] ?? b.matched[0] ?? ''}
                        onChange={(e) => setAllowWord((prev) => ({ ...prev, [b.id]: e.target.value }))}
                      />
                      <button
                        type="button"
                        className="dsu-btn dark"
                        onClick={() => run(() => api.falsePositiveAction(b.id, true, allowWord[b.id] ?? b.matched[0] ?? ''))}
                      >
                        오탐 인정
                      </button>
                      <button type="button" className="dsu-btn plain" onClick={() => run(() => api.falsePositiveAction(b.id, false))}>
                        유지
                      </button>
                    </span>
                  ) : b.fp_status === 'accepted' ? (
                    <span className="text-point">오탐으로 처리함</span>
                  ) : b.fp_status === 'rejected' ? (
                    <span className="text-[#777]">차단 유지</span>
                  ) : (
                    <span className="text-[#999]">-</span>
                  )}
                </td>
              </tr>
            ))}
            {board && board.blocked.length === 0 && (
              <tr>
                <td colSpan={6} className="!py-4 text-[#596775]">
                  차단된 글이 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <Notice className="mt-[10px] text-[13px]">
        ※ 의견 메시지 원문은 신고되었거나 서버가 차단한 것만 보입니다. 그 밖의 의견은 검토 목록에서 주제별 요약과 언급 인원으로만
        전달됩니다.
        <br />※ 신고된 메시지는 발신자와 받은 개설자를 확인할 수 있고, 처리 내역을 엑셀로 정리해 내려받습니다. '문제없음'으로 닫은
        신고는 발신자를 다시 가립니다.
        <br />※ 차단 기록과 자동 제재 현황의 발신자는 익명 표시(익명-○○○○)로만 보이며, 필요하면 메시지 기능을 제한하거나 해제합니다.
      </Notice>
    </div>
  )
}
