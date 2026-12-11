import { useCallback, useEffect, useState } from 'react'
import { api, distLabel, type AdminFunding, type DemandGroups, type ReviewBoard } from '../../api'
import { CountText, Notice, SectionTitle } from '../../components/ui'
import { useSession } from '../../session'

// 엑셀 미리보기에 보여 줄 열: 펀딩명 · 유형 · 신청 인원 · 검토 부서 · 주요 수요 근거 · 희망 교수 · 계획서 갱신 내용
const PREVIEW_COLUMNS = [0, 1, 2, 7, 8, 10, 11]

/**
 * 관리자: 학기말 검토 목록 · 계획서 갱신 · 엑셀 미리보기/다운로드 [기획서 ③ 관리자 화면] [목업 mockup_admin]
 * 목표 도달 건이 자동 등록되고, 검토 부서(전공→학과, 교양→교양 담당 부서, 비교과→운영 부서)별로 본다.
 */
export function ReviewTab() {
  const { version } = useSession()
  const [deptId, setDeptId] = useState('')
  const [kind, setKind] = useState('')
  const [board, setBoard] = useState<ReviewBoard | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [detail, setDetail] = useState<AdminFunding | null>(null)
  const [preview, setPreview] = useState<{ headers: string[]; rows: (string | number)[][]; applicant_total?: number; applicant_headers?: string[] } | null>(null)
  const [groups, setGroups] = useState<DemandGroups | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    let alive = true
    const department_id = deptId ? Number(deptId) : null
    Promise.all([api.reviewItems({ department_id, kind: kind || null }), api.exportPreview(department_id), api.demandGroups()])
      .then(([b, p, g]) => {
        if (!alive) return
        setBoard(b)
        setPreview(p)
        setGroups(g)
        setSelected((cur) => (cur && b.items.some((i) => i.funding_id === cur) ? cur : (b.items[0]?.funding_id ?? null)))
      })
      .catch((e: Error) => alive && setNotice(e.message))
    return () => {
      alive = false
    }
  }, [deptId, kind, version, tick])

  const loadDetail = useCallback((id: number) => api.adminFunding(id).then(setDetail), [])
  useEffect(() => {
    if (selected == null) {
      setDetail(null)
      return
    }
    loadDetail(selected).catch(() => setDetail(null))
  }, [selected, loadDetail, tick])

  // 계획서 갱신이 뒤에서 도는 동안에는 잠깐씩 다시 불러온다
  const pending = detail?.plan.status === 'pending'
  useEffect(() => {
    if (!pending) return
    const timer = setTimeout(() => setTick((t) => t + 1), 1500)
    return () => clearTimeout(timer)
  }, [pending, tick])

  const rerun = async () => {
    if (!detail) return
    setBusy(true)
    setNotice(null)
    try {
      await api.rerunPlan(detail.id)
      setNotice('지금까지의 의견 메시지로 계획서를 다시 갱신했습니다.')
      setTick((t) => t + 1)
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const download = async () => {
    setBusy(true)
    try {
      const name = await api.downloadExcel(deptId ? Number(deptId) : null)
      setNotice(
        `엑셀을 내려받았습니다: ${name} — 신청자의 학번·이름·학과·학년은 둘째 시트 '신청자 명단'에 있습니다 (엑셀 아래쪽 빨간 시트 탭, 또는 첫 시트 맨 오른쪽 '신청자 명단' 칸을 누르세요).`,
      )
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const plan = detail?.plan
  return (
    <div>
      <div className="dsu-filter">
        <label>
          검토 부서
          <select aria-label="검토 부서" className="dsu-input w-[170px]" value={deptId} onChange={(e) => setDeptId(e.target.value)}>
            <option value="">전체</option>
            {board?.departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} ({d.count})
              </option>
            ))}
          </select>
        </label>
        <label>
          형태
          <select aria-label="형태" className="dsu-input w-[84px]" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">전체</option>
            <option>신설</option>
            <option>재개설</option>
            <option>비교과</option>
          </select>
        </label>
        <span className="rounded-[2px] bg-tab px-2 py-[2px] text-[12px] font-bold text-white">관리자 전용</span>
        <button type="button" className="dsu-btn red ml-auto" onClick={download} disabled={busy || !board?.total}>
          엑셀 다운로드
        </button>
      </div>
      {notice && (
        <p role="status" className="m-0 mt-[8px] border border-[#b9d7ef] bg-[#eef6fd] px-3 py-[8px] font-bold text-[#1d5f9f]">
          {notice}
        </p>
      )}

      <SectionTitle total={board?.total ?? 0} sub="· 참여 의향">
        학기말 검토 목록
      </SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table min-w-[900px]">
          <thead>
            <tr>
              <th>펀딩명</th>
              <th>형태</th>
              <th>신청 인원 / 목표</th>
              <th>검토 부서</th>
              <th>주요 수요 근거</th>
              <th>희망 교수</th>
              <th>계획서</th>
            </tr>
          </thead>
          <tbody>
            {board?.items.map((r) => (
              <tr
                key={r.funding_id}
                className={`clickable ${selected === r.funding_id ? 'selected' : ''}`}
                onClick={() => setSelected(r.funding_id)}
              >
                <td className="left font-bold">
                  <button
                    type="button"
                    className="border-0 bg-transparent p-0 text-left font-bold text-inherit hover:underline"
                    onClick={(e) => {
                      e.stopPropagation()
                      setSelected(r.funding_id)
                    }}
                  >
                    {r.title}
                  </button>
                  {r.proposer_role === 'professor' && <span className="dsu-badge ml-1">교수 제안</span>}
                </td>
                <td className="whitespace-nowrap">{r.kind_label}</td>
                <td>
                  <CountText f={r} />
                </td>
                <td className="whitespace-nowrap">{r.review_department}</td>
                <td className="left">{r.basis}</td>
                <td className="whitespace-nowrap">{r.professors}</td>
                <td className="whitespace-nowrap">
                  {r.plan_status === 'pending' ? (
                    <span className="text-[#777]">갱신 중…</span>
                  ) : r.plan_changes.length > 0 ? (
                    <span className="font-bold text-brand">갱신됨</span>
                  ) : (
                    <span className="text-[#777]">초안</span>
                  )}
                </td>
              </tr>
            ))}
            {board && board.items.length === 0 && (
              <tr>
                <td colSpan={7} className="!py-4 text-[#596775]">
                  목표 인원에 도달한 펀딩이 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="m-0 mt-[7px] text-[12px] text-[#777]">
        ※ 목표 인원에 도달하면 자동으로 등록됩니다. {board?.review_notice}
      </p>

      {/* 같은 수요 묶음: 표현이 달라도 학습 목표가 같은 펀딩을 묶어 중복 제외 합계를 낸다 [기획서 ① ②] */}
      <section aria-label="같은 수요 묶음">
        <SectionTitle total={groups?.total ?? 0} sub="· 표현이 달라도 학습 목표가 같은 펀딩">
          같은 수요 묶음
        </SectionTitle>
        <div className="dsu-table-wrap">
          <table className="dsu-table sm:min-w-[720px]">
            <thead>
              <tr>
                <th>묶음</th>
                <th>펀딩명 · 신청 인원 / 목표</th>
                <th>유사도</th>
                <th>묶음 합계 (중복 제외)</th>
                <th>합계 기준</th>
              </tr>
            </thead>
            <tbody>
              {groups?.groups.map((g) => (
                <tr key={g.no}>
                  <td className="whitespace-nowrap">묶음 {g.no}</td>
                  <td className="left">
                    {g.members.map((m) => (
                      <span key={m.funding_id} className="block">
                        {m.title}
                        {m.proposer_role === 'professor' && <span className="dsu-badge ml-1">교수 제안</span>}
                        <span className="ml-2 whitespace-nowrap text-[13px] text-[#555]">
                          {m.kind_label} · <b>{m.count}</b> / {m.goal} · {m.status_label}
                        </span>
                      </span>
                    ))}
                  </td>
                  <td className="whitespace-nowrap">{g.similarity === null ? '같은 과목' : `${g.similarity.toFixed(2)}${g.same_course ? ' · 같은 과목' : ''}`}</td>
                  <td className="whitespace-nowrap">
                    <b className={g.reached ? 'text-point' : ''}>{g.total}</b> / {g.goal}명
                    {g.overlap > 0 && <span className="block text-[12px] text-[#777]">단순 합 {g.summed}명 − 중복 {g.overlap}명</span>}
                  </td>
                  <td className={`whitespace-nowrap font-bold ${g.reached ? 'text-point' : 'text-[#777]'}`}>
                    {g.reached ? (g.any_member_reached ? '목표 도달' : '합치면 목표 도달') : '합쳐도 목표 미달'}
                  </td>
                </tr>
              ))}
              {groups && groups.total === 0 && (
                <tr>
                  <td colSpan={5} className="!py-4 text-[#777]">
                    지금은 같은 수요로 묶이는 펀딩이 없습니다.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="m-0 mt-[7px] text-[12px] text-[#777]">
          ※ {groups?.notice} 묶는 기준(펀딩끼리의 학습 목표 유사도 {groups?.threshold.toFixed(2)} 이상)은 기준 설정에서 바꿉니다.
          {groups && groups.not_compared > 0 && ` AI가 꺼져 있어 ${groups.not_compared}건은 아직 비교하지 못했습니다.`}
        </p>
      </section>

      {detail && plan && (
        <section aria-label="계획서 갱신">
          <SectionTitle sub={`· ${detail.title}`}>계획서 갱신</SectionTitle>
          <table className="dsu-detail">
            <tbody>
              {plan.status === 'pending' ? (
                <tr>
                  <th>갱신</th>
                  <td>의견 메시지 요약을 반영해 계획서를 갱신하는 중입니다…</td>
                </tr>
              ) : plan.changes.length === 0 ? (
                <tr>
                  <th>갱신</th>
                  <td className="text-[#666]">
                    {plan.status === 'failed'
                      ? '갱신하지 못했습니다. 다시 갱신을 눌러 주세요.'
                      : '여러 명이 함께 요청한 주제가 아직 없어 초안 그대로입니다.'}
                  </td>
                </tr>
              ) : (
                plan.changes.map((c) => (
                  <tr key={c.label}>
                    <th>{c.label}</th>
                    <td>
                      <div className="grid gap-x-3 gap-y-[3px] sm:grid-cols-[44px_1fr]">
                        <b>기존</b>
                        <span>{c.before}</span>
                        <b className="text-brand">갱신</b>
                        <span className="font-bold text-brand">{c.after}</span>
                        <b>근거</b>
                        <span>{c.basis}</span>
                      </div>
                    </td>
                  </tr>
                ))
              )}
              <tr>
                <th>
                  의견 요약
                  <br />
                  <span className="text-[12px] font-normal">(주제 · 언급 인원)</span>
                </th>
                <td>
                  {plan.topics.length === 0 ? (
                    <span className="text-[#666]">여러 명이 함께 언급한 주제가 아직 없습니다.</span>
                  ) : (
                    <span className="flex flex-wrap gap-[6px]">
                      {plan.topics.map((t) => (
                        <span key={t.topic} className="dsu-chip">
                          {t.topic} <b>{t.count}명</b>
                        </span>
                      ))}
                    </span>
                  )}
                  <p className="m-0 mt-[6px] text-[12px] text-[#777]">
                    ※ 의견 {plan.message_count}건 · 보낸 학생 {plan.sender_count}명. 원문은 보이지 않고 주제와 인원만 전달됩니다.
                    {plan.topic_source === 'ai' && ' 주제는 키워드 사전과 AI가 뽑고, 언급 인원은 서버가 셉니다.'}
                    {plan.topic_source === 'keyword' && ' 키워드 사전으로 집계했습니다.'}
                    {plan.hidden_topics > 0 && ` 3명 미만이 언급한 주제 ${plan.hidden_topics}개는 표시하지 않습니다.`}
                  </p>
                </td>
              </tr>
              <tr>
                <th>
                  계획서
                  <br />
                  <span className="text-[12px] font-normal">({plan.format})</span>
                </th>
                <td>
                  <ol className="m-0 list-none gap-x-8 p-0 sm:columns-2">
                    {plan.items.map((it, i) => {
                      const changed = plan.base_items[i] && plan.base_items[i].topic !== it.topic
                      return (
                        <li key={it.no} className="mb-[2px] flex break-inside-avoid gap-2">
                          <span className="w-[42px] shrink-0 font-bold text-[#555]">
                            {it.no}
                            {plan.unit}
                          </span>
                          <span className={changed ? 'font-bold text-brand' : ''}>{it.topic}</span>
                        </li>
                      )
                    })}
                  </ol>
                  <p className="m-0 mt-[6px] text-[12px] text-[#777]">
                    ※ {plan.disclaimer}
                    {plan.method && ` (반영 방식: ${plan.method})`}
                  </p>
                </td>
              </tr>
              <tr>
                <th>신청 분포</th>
                <td className="text-[13px]">
                  {detail.distribution.hidden ? (
                    detail.distribution.notice
                  ) : (
                    <>
                      학과: {detail.distribution.by_department.map((d) => distLabel(d)).join(', ')}
                      <br />
                      학년: {detail.distribution.by_grade.map((d) => distLabel(d)).join(', ')}
                    </>
                  )}
                </td>
              </tr>
              {detail.history.length > 0 && (
                <tr>
                  <th>반복 수요</th>
                  <td className="text-[13px]">
                    {detail.history.map((h) => (
                      <span key={`${h.semester}${h.title}`} className="block">
                        {h.semester} 모집 · {h.title} · {h.count}/{h.goal} ({h.result})
                      </span>
                    ))}
                  </td>
                </tr>
              )}
              <tr>
                <th>결과 기록</th>
                <td className="text-[13px] text-[#666]">
                  개설 결과: - · 폐강 여부: - · 수강신청/MYDEX 전환 인원: -
                  <br />※ {board?.result_notice}
                </td>
              </tr>
            </tbody>
          </table>
          <div className="mt-[10px] flex justify-end">
            <button type="button" className="dsu-btn plain" onClick={rerun} disabled={busy || plan.status === 'pending'}>
              계획서 다시 갱신
            </button>
          </div>
        </section>
      )}

      <SectionTitle total={preview?.rows.length ?? 0} sub="· 부서별 검토 자료">
        엑셀 미리보기
      </SectionTitle>
      {/* 한눈에 보이게 핵심 열만 미리 보여 준다 [목업]. 나머지 열은 엑셀 파일에 들어 있다 */}
      <div className="dsu-table-wrap">
        <table className="dsu-table min-w-[820px] text-[13px]">
          <thead>
            <tr>
              {PREVIEW_COLUMNS.map((j) => (
                <th key={j}>{preview?.headers[j]}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {preview?.rows.map((row, i) => (
              <tr key={i}>
                {PREVIEW_COLUMNS.map((j) => (
                  <td key={j} className={j === 2 ? '' : j === 11 ? 'left' : 'left whitespace-nowrap'}>
                    {row[j]}
                    {j === 2 && '명'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Notice className="mt-[10px] text-[13px]">
        <span data-testid="export-applicants">
          ※ <b>엑셀의 '신청자 명단' 시트</b>에 목표에 도달한 펀딩의 신청 <b>{preview?.applicant_total ?? 0}건</b>이 한 줄씩 들어 있습니다 (
          {(preview?.applicant_headers ?? []).join(' · ')}). 여러 펀딩에 신청한 학생은 펀딩마다 한 줄입니다. 모두 가상 계정이며, 의견
          메시지와는 연결하지 않습니다.
        </span>
        <br />※ 엑셀 파일에는 위 내용에 더해 {preview?.headers.filter((_, j) => !PREVIEW_COLUMNS.includes(j)).join(' · ')} 열과 계획서 시트, 같은 수요 묶음
        시트(전체 부서 기준)가 들어 있습니다.
        <br />※ {board?.result_guide} 학점 인정·수강 대상·담당 교수는 학교가 정합니다.
      </Notice>
    </div>
  )
}
