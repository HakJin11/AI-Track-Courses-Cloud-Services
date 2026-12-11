import { useEffect, useState } from 'react'
import { api, distLabel, type MessageItem, type MyFunding, type SanctionState } from '../../api'
import { CountText, DDay, KindText, Notice, SectionTitle, StatusText } from '../../components/ui'
import { confirmDialog } from '../../components/ConfirmDialog'
import { useSession } from '../../session'
import { FundingReviser } from './FundingReviser'

function remaining(seconds: number): string {
  if (seconds >= 3600) return `${Math.floor(seconds / 3600)}시간 ${Math.ceil((seconds % 3600) / 60)}분`
  if (seconds >= 60) return `${Math.ceil(seconds / 60)}분`
  return `${seconds}초`
}

/** 의견 메시지: 개설자는 받은 메시지(익명)를 보고 신고할 수 있고, 신청자는 보낸 메시지를 본다 [기획서 ③] */
export function MessagesTab() {
  const { user, version } = useSession()
  const [received, setReceived] = useState<MessageItem[]>([])
  const [sent, setSent] = useState<MessageItem[]>([])
  const [reasons, setReasons] = useState<string[]>([])
  const [sanction, setSanction] = useState<SanctionState | null>(null)
  const [reason, setReason] = useState<Record<number, string>>({})
  const [notice, setNotice] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    let alive = true
    api
      .myMessages()
      .then((res) => {
        if (!alive) return
        setReceived(res.received)
        setSent(res.sent)
        setReasons(res.report_reasons)
        setSanction(res.sanction)
        setLoaded(true)
      })
      .catch((e: Error) => alive && setNotice(e.message))
    return () => {
      alive = false
    }
  }, [version, tick])

  const report = async (m: MessageItem) => {
    const why = reason[m.id] ?? reasons[0] ?? '기타'
    if (!(await confirmDialog({ title: '메시지 신고', body: `이 메시지를 '${why}' 사유로 신고할까요?\n관리자는 신고된 메시지의 원문과 보낸 사람을 확인합니다.`, okLabel: '신고', danger: true }))) return
    try {
      const res = await api.reportMessage(m.id, why)
      setNotice(res.message)
    } catch (e) {
      setNotice((e as Error).message)
    }
    setTick((t) => t + 1)
  }

  // 받은 의견이 있는 개설자·교수는 받은 메시지를, 보내기만 하는 학생은 보낸 메시지를 먼저 본다
  const receivedFirst = received.length > 0 || user.role !== 'student'
  const sentBlock = (
    <>
      {user.role === 'student' && (
        <>
          <SectionTitle total={sent.length}>보낸 메시지</SectionTitle>
          {sent.length === 0 ? (
            <Notice>
              보낸 메시지가 없습니다.
              <br />※ 신청한 펀딩의 상세 화면에서 '개설자에게 메시지'로 수업에 바라는 내용을 보낼 수 있습니다.
            </Notice>
          ) : (
            <>
            <MessageCards items={sent} timeLabel="보낸 시각" />
            <div className="dsu-table-wrap max-sm:hidden">
              <table className="dsu-table min-w-[560px]">
                <thead>
                  <tr>
                    <th>펀딩명</th>
                    <th>내용</th>
                    <th>보낸 시각</th>
                  </tr>
                </thead>
                <tbody>
                  {sent.map((m) => (
                    <tr key={m.id}>
                      <td className="whitespace-nowrap">{m.funding_title}</td>
                      <td className="left">{m.body}</td>
                      <td className="whitespace-nowrap">{m.created_at.replace('T', ' ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            </>
          )}
        </>
      )}
    </>
  )
  const receivedBlock = (
    <>
      <SectionTitle total={received.length}>받은 메시지</SectionTitle>
      {received.length === 0 ? (
        <Notice>
          받은 메시지가 없습니다.
          <br />※ {user.role === 'professor' ? '등록한 주제' : '내가 연 펀딩'}의 신청자가 보낸 의견이 이곳에 익명으로 모입니다.
        </Notice>
      ) : (
        <>
        <MessageCards
          items={received}
          timeLabel="받은 시각"
          note="보낸 사람은 표시되지 않습니다"
          action={(m) =>
            m.reported ? (
              <span className="text-[13px] text-[#999]">신고함</span>
            ) : (
              <details className="message-report">
                <summary>부적절한 메시지 신고</summary>
                <span className="mt-[6px] flex items-center gap-2">
                <select
                  aria-label="신고 사유"
                  className="dsu-input min-w-0 flex-1"
                  value={reason[m.id] ?? reasons[0] ?? ''}
                  onChange={(e) => setReason((prev) => ({ ...prev, [m.id]: e.target.value }))}
                >
                  {reasons.map((r) => (
                    <option key={r}>{r}</option>
                  ))}
                </select>
                <button type="button" className="dsu-btn line" onClick={() => report(m)}>
                  신고
                </button>
                </span>
              </details>
            )
          }
        />
        <div className="dsu-table-wrap max-sm:hidden">
          <table className="dsu-table min-w-[640px]">
            <thead>
              <tr>
                <th>펀딩명</th>
                <th>내용 (보낸 사람은 표시되지 않습니다)</th>
                <th>받은 시각</th>
                <th>신고</th>
              </tr>
            </thead>
            <tbody>
              {received.map((m) => (
                <tr key={m.id}>
                  <td className="whitespace-nowrap">{m.funding_title}</td>
                  <td className="left">{m.body}</td>
                  <td className="whitespace-nowrap">{m.created_at.replace('T', ' ')}</td>
                  <td className="whitespace-nowrap">
                    {m.reported ? (
                      <span className="text-[#999]">신고함</span>
                    ) : (
                      <span className="inline-flex items-center gap-1">
                        <select
                          aria-label="신고 사유"
                          className="dsu-input w-[104px]"
                          value={reason[m.id] ?? reasons[0] ?? ''}
                          onChange={(e) => setReason((prev) => ({ ...prev, [m.id]: e.target.value }))}
                        >
                          {reasons.map((r) => (
                            <option key={r}>{r}</option>
                          ))}
                        </select>
                        <button type="button" className="dsu-btn line" onClick={() => report(m)}>
                          신고
                        </button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </>
      )}
    </>
  )

  return (
    <div>
      {sanction && (sanction.restricted || sanction.violations > 0) && (
        <Notice className="mt-[11px]">
          {sanction.restricted ? (
            <>
              <b>메시지 기능이 제한되어 있습니다.</b> 남은 시간: 약 {remaining(sanction.remaining_seconds)}
              {sanction.needs_admin && ' · 관리자가 확인합니다.'}
            </>
          ) : (
            <>표현 점검 경고 {sanction.violations}회 — 누적되면 메시지 기능이 일정 시간 제한됩니다.</>
          )}
        </Notice>
      )}
      {notice && (
        <p role="status" className="m-0 mt-[11px] border border-[#b9d7ef] bg-[#eef6fd] px-3 py-[8px] font-bold text-[#1d5f9f]">
          {notice}
        </p>
      )}

      {!loaded ? null : receivedFirst ? (
        <>
          {receivedBlock}
          {sentBlock}
        </>
      ) : (
        <>
          {sentBlock}
          {receivedBlock}
        </>
      )}

      <p className="m-0 mt-[7px] text-[12px] text-[#777]">
        ※ 메시지는 공개 댓글이 아니라 개설자에게만 익명으로 전달됩니다. 학교에는 원문 대신 주제별 요약과 언급 인원만 전달합니다.
        다만 신고된 메시지는 학교(관리자)가 원문과 보낸 사람을 확인할 수 있습니다.
      </p>
    </div>
  )
}

/** 내가 연 펀딩 (교수는 내 주제): 신청 인원 · 학과·학년 분포 · 메시지 주제 요약 [기획서 ⑥ 교수 활용] */
export function MyFundings({ title, nominated = false }: { title: string; nominated?: boolean }) {
  const { version } = useSession()
  const [items, setItems] = useState<MyFunding[] | null>(null)
  const [editing, setEditing] = useState<number | null>(null) // 고치는 중인 펀딩 [결정 12.11]
  const [saved, setSaved] = useState<string | null>(null)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    let alive = true
    ;(nominated ? api.myNominations() : api.myFundings())
      .then((res) => alive && setItems(res.items))
      .catch(() => alive && setItems([]))
    return () => {
      alive = false
    }
  }, [version, nominated, tick])

  useEffect(() => {
    setEditing(null)
    setSaved(null)
  }, [version])

  return (
    <div>
      <SectionTitle total={items?.length ?? 0}>{title}</SectionTitle>
      {items && items.length === 0 ? (
        <Notice>
          {nominated ? (
            <>
              아직 나를 희망 교수로 지목한 펀딩이 없습니다.
              <br />※ 학생이 새 펀딩을 열 때 희망 교수 후보로 고르면 여기에 나타납니다.
            </>
          ) : (
            <>
              {title.includes('주제') ? '아직 올린 주제가 없습니다.' : '아직 연 펀딩이 없습니다.'}
              <br />※{' '}
              {title.includes('주제')
                ? '구상 중인 강의 주제를 학과 회의에 올리기 전에 먼저 올려 학생 수요를 확인할 수 있습니다. 개설 여부는 학과 회의 등 검토 부서와 학교가 정합니다.'
                : '찾는 수업이 없으면 직접 열어 같은 수요를 모아 보세요.'}
            </>
          )}
        </Notice>
      ) : (
        <div className="dsu-table-wrap application-history">
          <table className="dsu-table min-w-[820px]">
            <thead>
              <tr>
                <th>형태</th>
                <th>펀딩명</th>
                <th>신청 인원 / 목표</th>
                <th>마감</th>
                <th>상태</th>
                <th>학과 · 학년 분포</th>
                <th>{nominated ? '의견 주제 요약 (3명 이상 언급)' : '메시지 주제 요약 (언급 인원)'}</th>
                {!nominated && <th>수정</th>}
              </tr>
            </thead>
            <tbody>
              {items?.map((f) => (
                <tr key={f.id}>
                  <td data-label="형태">
                    <KindText kind={f.kind} />
                  </td>
                  <td className="left application-title" data-label="펀딩명">
                    <span>
                      {f.title}
                      {f.proposer_role === 'professor' && <span className="dsu-badge ml-1">교수 제안</span>}
                    </span>
                  </td>
                  <td data-label="신청 인원 / 목표">
                    <CountText f={f} />
                  </td>
                  <td data-label="마감">
                    <DDay f={f} />
                  </td>
                  <td data-label="상태">
                    <StatusText f={f} />
                  </td>
                  <td className="left stack text-[13px]" data-label="학과 · 학년 분포">
                    {f.distribution.hidden ? (
                      <span className="text-[#777]">인원이 적어 표시하지 않음</span>
                    ) : (
                      <span>
                        {f.distribution.by_department.map((d) => distLabel(d, false)).join(', ')}
                        <br />
                        {f.distribution.by_grade.map((d) => distLabel(d, false)).join(', ')}
                      </span>
                    )}
                  </td>
                  <td className="left stack text-[13px]" data-label={nominated ? '의견 주제' : '메시지 주제'}>
                    {f.topics.length === 0 ? (
                      <span className="text-[#777]">받은 의견 {f.message_count}건</span>
                    ) : (
                      f.topics.map((t) => `${t.topic} ${t.count}명`).join(', ')
                    )}
                  </td>
                  {!nominated && (
                    <td data-label="수정">
                      {f.can_revise ? (
                        <button
                          type="button"
                          className="dsu-btn line"
                          data-testid="revise-open"
                          aria-expanded={editing === f.id}
                          onClick={() => {
                            setSaved(null)
                            setEditing(editing === f.id ? null : f.id)
                          }}
                        >
                          {editing === f.id ? '닫기' : '수정'}
                        </button>
                      ) : (
                        <span className="text-[12px] text-[#777]" title="모집 중인 펀딩만 고칠 수 있습니다">
                          -
                        </span>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!nominated && items && items.length > 0 && (
        <p className="m-0 mt-[7px] text-[12px] text-[#777]">
          ※ 받은 의견을 보고 설명과 계획서를 고치려면 '수정'을 누르세요. 고칠 내용을 한두 줄로 적으면 AI가 고친 안을 보여 주고, 내가 확인해야
          반영됩니다. 모집 중에만 고칠 수 있습니다.
        </p>
      )}
      {saved && (
        <p className="m-0 mt-[8px] border border-[#b7d4ea] bg-[#eef6fc] px-3 py-[9px] font-bold text-[#1d5f9f]" role="status" data-testid="revise-saved">
          {saved}
        </p>
      )}
      {editing !== null && (
        <FundingReviser
          key={editing}
          fundingId={editing}
          onClose={() => setEditing(null)}
          onSaved={(message) => {
            setEditing(null)
            setSaved(message)
            setTick((t) => t + 1)
          }}
        />
      )}
      {nominated && items && items.length > 0 && (
        <p className="m-0 mt-[7px] text-[12px] text-[#777]">
          ※ 학생들이 희망 교수 후보로 고른 펀딩입니다. 의견은 원문 대신 주제와 언급 인원만 보입니다. 담당 교수는 학교가 정합니다.
        </p>
      )}
    </div>
  )
}

/** 휴대폰용 메시지 목록: 같은 펀딩의 메시지를 묶어 펀딩명은 한 번만 쓰고, 신고는 카드 안에서 한다 */
function MessageCards({ items, timeLabel, note, action }: { items: MessageItem[]; timeLabel: string; note?: string; action?: (m: MessageItem) => React.ReactNode }) {
  const groups: { id: number; title: string; items: MessageItem[] }[] = []
  for (const m of items) {
    const g = groups.find((x) => x.id === m.funding_id)
    if (g) g.items.push(m)
    else groups.push({ id: m.funding_id, title: m.funding_title, items: [m] })
  }
  return (
    <div className="message-cards sm:hidden">
      {groups.map((g) => (
        <section key={g.id} aria-label={g.title}>
          <h3>
            {g.title} <span>{g.items.length}건{note ? ` · ${note}` : ''}</span>
          </h3>
          <ul>
            {g.items.map((m) => (
              <li key={m.id}>
                <p>{m.body}</p>
                <span className="message-time">
                  {timeLabel} {m.created_at.replace('T', ' ')}
                </span>
                {action && <div className="message-action">{action(m)}</div>}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}
