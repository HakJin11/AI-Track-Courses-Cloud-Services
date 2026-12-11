import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { api, type CourseHit, type Funding, type FundingDetail, type SearchResult } from '../../api'
import { CountText, DDay, formLabel, KindText, Notice, SectionTitle, StatusText } from '../../components/ui'
import { confirmDialog } from '../../components/ConfirmDialog'
import { DEMO_QUERY } from '../../components/GuideBox'
import { useSession } from '../../session'
import { CourseGuidePanel, FundingDetailPanel } from './FundingDetailPanel'

type Selected = { type: 'funding'; id: number } | { type: 'course'; course: CourseHit } | null
type SortKey = 'goal' | 'deadline' | 'id'

/** 유사도 숫자를 학생이 읽을 수 있는 말로 함께 보여 준다 (숫자는 그대로 둔다) [설계] */
export function matchLabel(score: number): string {
  if (score >= 0.7) return '많이 비슷'
  if (score >= 0.6) return '비슷'
  return '일부 겹침'
}

/** 후보 한 줄의 표시 말: 유사도는 기준 미만이지만 검색어가 이름·키워드에 그대로 있어 붙은 후보는 '단어 일치' [결정 12.6] */
function hitLabel(item: { score: number; matched: string[] }): string {
  return item.matched.length > 0 ? '단어 일치' : matchLabel(item.score)
}

/** 목록 정렬: 목표까지 남은 인원이 적은 모집 중 펀딩이 먼저, 이미 목표에 도달한 펀딩은 그 뒤 [설계] */
function sortFundings(items: Funding[], key: SortKey): Funding[] {
  if (key === 'id') return items
  const day = (f: Funding) => f.d_day ?? 9999
  const out = [...items]
  if (key === 'deadline') return out.sort((a, b) => day(a) - day(b) || a.id - b.id)
  const left = (f: Funding) => f.goal - f.count
  return out.sort((a, b) => {
    const ra = left(a) > 0 ? 0 : 1
    const rb = left(b) > 0 ? 0 : 1
    if (ra !== rb) return ra - rb
    if (ra === 0 && left(a) !== left(b)) return left(a) - left(b)
    return day(a) - day(b) || a.id - b.id
  })
}

/** 펀딩 찾기: 모집 중 목록 → 검색(개설 강의 + 유사 펀딩 비교) → 상세 · 신청 [기획서 ③] [목업] */
export function FindTab({
  newLabel,
  onNewFunding,
  start,
}: {
  newLabel: string | null
  onNewFunding: () => void
  /** 다른 탭에서 넘어올 때: 이 검색어로 바로 찾거나, 방금 연 펀딩을 골라 둔다 */
  start?: { query?: string; fundingId?: number; message?: string; shareTitle?: string } | null
}) {
  const { info, user, version, bump } = useSession()
  const [deptId, setDeptId] = useState('')
  const [grade, setGrade] = useState('')
  const [kind, setKind] = useState('')
  const [keyword, setKeyword] = useState(start?.query ?? '')
  const [rawList, setRawList] = useState<Funding[] | null>(null)
  const [sort, setSort] = useState<SortKey>('goal')
  const list = useMemo(() => (rawList ? sortFundings(rawList, sort) : null), [rawList, sort])
  const [search, setSearch] = useState<SearchResult | null>(null)
  const [selected, setSelected] = useState<Selected>(start?.fundingId ? { type: 'funding', id: start.fundingId } : null)
  const [detail, setDetail] = useState<FundingDetail | null>(null)
  const [message, setMessage] = useState<{ kind: 'ok' | 'error'; text: string } | null>(
    start?.message
      ? { kind: 'ok', text: start.fundingId && user.role === 'student' ? `${start.message} 공유 버튼으로 친구에게 알려 사람을 모아 보세요.` : start.message }
      : null,
  )
  const [busy, setBusy] = useState(false)
  const [searching, setSearching] = useState(false)
  // 휴대폰: 학과·학년·형태·정렬은 접어 두고 검색창을 먼저 보여 준다
  const [moreFilters, setMoreFilters] = useState(false)
  const filterCount = [deptId, grade, kind].filter(Boolean).length
  const detailRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const messageRef = useRef<HTMLDivElement>(null)
  // 새 펀딩을 막 열고 넘어왔으면: 상세가 뜨는 대로 안내 자리로 내려 준다 (목록 맨 위에 남겨 두면 성공한 줄 모른다)
  const scrollToCreated = useRef(Boolean(start?.fundingId))
  const activeQuery = search?.query ?? null

  // 목록 (필터·계정·초기화가 바뀌면 다시)
  useEffect(() => {
    let alive = true
    api
      .fundings({ department_id: deptId ? Number(deptId) : null, grade: grade ? Number(grade) : null, kind: kind || null })
      .then((res) => alive && setRawList(res.items))
      .catch((e: Error) => alive && setMessage({ kind: 'error', text: e.message }))
    return () => {
      alive = false
    }
  }, [deptId, grade, kind, version])

  // 검색 결과도 인원이 바뀌면 다시 (같은 검색어는 서버가 임베딩을 다시 계산하지 않는다)
  useEffect(() => {
    if (!activeQuery) return
    let alive = true
    api
      .search(activeQuery)
      .then((res) => alive && setSearch(res))
      .catch(() => undefined)
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version])

  // 공유 링크로 들어와 그 펀딩만 보여 주는 중인가 [결정 12.11]
  const [shareOnly, setShareOnly] = useState(false)

  // 목록 화면에서는 첫 펀딩을 선택해 둔다
  useEffect(() => {
    if (search || !list) return
    if (selected?.type === 'funding' && list.some((f) => f.id === selected.id)) return
    setSelected(list.length ? { type: 'funding', id: list[0].id } : null)
    // 데모 초기화 등으로 공유받은 펀딩이 목록에서 사라졌으면 다른 펀딩을 그 펀딩처럼 보여 주지 않는다
    if (shareOnly) {
      setShareOnly(false)
      setMessage(null)
    }
  }, [list, search, selected, shareOnly])

  const selectedId = selected?.type === 'funding' ? selected.id : null
  useEffect(() => {
    if (selectedId == null) {
      setDetail(null)
      return
    }
    let alive = true
    api
      .funding(selectedId)
      .then((d) => alive && setDetail(d))
      .catch((e: Error) => {
        if (!alive) return
        setDetail(null)
        setSelected(null) // 초기화로 사라진 펀딩이면 선택을 푼다
        if (!String(e.message).includes('찾을 수 없')) setMessage({ kind: 'error', text: e.message })
      })
    return () => {
      alive = false
    }
  }, [selectedId, version])

  useEffect(() => {
    if (!scrollToCreated.current || !detail || detail.id !== start?.fundingId) return
    scrollToCreated.current = false
    setTimeout(() => messageRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 100)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail])

  // 목표 도달 직후에는 서버가 의견을 모아 계획서를 갱신하는 중이다 → 반영 내용이 생기면 화면에 바로 보여 준다
  const waitingPlan = detail?.status === 'reached' && !detail.syllabus?.changes.length
  const detailId = detail?.id
  useEffect(() => {
    if (!waitingPlan || detailId == null) return
    let tries = 0
    const timer = setInterval(async () => {
      tries += 1
      try {
        const d = await api.funding(detailId)
        if (d.syllabus?.changes.length) {
          setDetail((cur) => (cur && cur.id === d.id ? d : cur))
          clearInterval(timer)
        }
      } catch {
        // 다음 차례에 다시 확인한다
      }
      if (tries >= 8) clearInterval(timer)
    }, 3000)
    return () => clearInterval(timer)
  }, [waitingPlan, detailId])

  const runSearch = async (e?: FormEvent, text?: string) => {
    e?.preventDefault()
    const q = (text ?? keyword).trim()
    if (text !== undefined) setKeyword(text)
    setMessage(null)
    if (!q) {
      setSearch(null)
      return
    }
    setSearching(true)
    try {
      const res = await api.search(q)
      setSearch(res)
      // 펀딩 이름 그대로 찾았으면(공유 링크 등) 그 펀딩을, 아니면 가장 비슷한 펀딩을 골라 둔다
      const fundings = res.items.filter((i): i is Extract<typeof i, { type: 'funding' }> => i.type === 'funding')
      const firstFunding = fundings.find((i) => i.title === q) ?? fundings[0]
      setSelected(firstFunding ? { type: 'funding', id: firstFunding.id } : null)
      // 휴대폰처럼 결과가 화면 아래로 밀려 있으면 결과 자리로 내려 준다 (검색이 된 줄 모르고 지나치지 않게)
      requestAnimationFrame(() => {
        const el = listRef.current
        if (el && el.getBoundingClientRect().top > window.innerHeight * 0.6) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
      })
    } catch (err) {
      setMessage({ kind: 'error', text: (err as Error).message })
    } finally {
      setSearching(false)
    }
  }

  // 새 펀딩 화면에서 '펀딩 찾기에서 비교하기'로 넘어왔으면 그 검색어로 바로 찾는다
  useEffect(() => {
    if (start?.query) runSearch()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 공유 링크로 들어왔을 때: 모집 목록에서 같은 이름의 펀딩을 골라 그 펀딩만 보여 준다 [결정 12.11]
  // (친구가 보낸 링크를 열었는데 검색 조건과 16건 목록이 먼저 나오면 어느 펀딩인지 찾아야 한다.
  //  '다른 펀딩도 보기'를 누르면 평소 화면으로 돌아간다)
  // (방문자마다 시연 데이터가 따로라 번호 대신 이름으로 찾는다. 목록에 없으면 그 이름으로 검색해 비슷한 것을 보여 준다)
  const [pendingShare, setPendingShare] = useState(start?.shareTitle ?? null)
  const leaveShare = () => {
    setShareOnly(false)
    setMessage(null)
    window.scrollTo({ top: 0 })
  }
  useEffect(() => {
    if (!pendingShare || !list) return
    setPendingShare(null)
    const found = list.find((f) => f.title === pendingShare)
    if (!found) {
      const title = pendingShare
      runSearch(undefined, title).then(() =>
        setMessage({ kind: 'ok', text: `공유받은 펀딩 '${title}'이(가) 지금 모집 목록에 없어 이름으로 비슷한 펀딩을 찾았습니다.` }),
      )
      return
    }
    setSelected({ type: 'funding', id: found.id })
    setShareOnly(true)
    setMessage({ kind: 'ok', text: `공유받은 펀딩 '${found.title}'입니다. 마음에 들면 신청해 주세요.` })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list, pendingShare])

  // 학과·학년·형태 필터는 모집 목록용이다. 검색 결과를 보다가 바꾸면 목록으로 돌아간다.
  const filterBy = (setter: (value: string) => void, value: string) => {
    setter(value)
    setSearch(null)
    setMessage(null)
  }

  const showAll = () => {
    setKeyword('')
    setDeptId('')
    setGrade('')
    setKind('')
    setSearch(null)
    setMessage(null)
  }

  const pick = (next: Selected) => {
    setSelected(next)
    if (window.innerWidth < 1024) setTimeout(() => detailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
  }

  const act = useCallback(
    async (id: number, action: 'apply' | 'cancel') => {
      if (action === 'cancel' && !(await confirmDialog({ title: '신청 취소', body: '이 펀딩의 신청을 취소할까요?\n취소하면 인원이 바로 다시 집계됩니다.', okLabel: '신청 취소', danger: true }))) return
      // 신청 전 확인: 장난·허수 신청을 줄이려고 '실제로 수강할 의사'를 꼭 받는다 [결정 12.8]
      if (
        action === 'apply' &&
        !(await confirmDialog({
          title: '펀딩 신청',
          body: '신청은 이 수업이 열리면 듣겠다는 참여 의향을 학교에 알리는 것입니다.\n펀딩마다 한 번만 신청할 수 있고, 모집 중에는 취소할 수 있습니다.',
          okLabel: '신청',
          check: '개설되면 실제로 수강할 의사가 있습니다',
        }))
      )
        return
      setBusy(true)
      setMessage(null)
      try {
        const res = action === 'apply' ? await api.apply(id) : await api.cancel(id)
        setSelected({ type: 'funding', id })
        setDetail(res.funding)
        setMessage({ kind: 'ok', text: res.message })
        bump()
      } catch (err) {
        setMessage({ kind: 'error', text: (err as Error).message })
        bump()
      } finally {
        setBusy(false)
      }
    },
    [bump],
  )

  const isStudent = user.role === 'student'
  const applyCell = (f: Funding) =>
    f.applied ? (
      <button type="button" className="dsu-btn done" disabled>
        신청 완료
      </button>
    ) : (
      <button
        type="button"
        className="dsu-btn plain"
        disabled={busy || !f.can_apply}
        title={!isStudent ? '신청은 학생 계정만 할 수 있습니다' : undefined}
        onClick={(e) => {
          e.stopPropagation()
          act(f.id, 'apply')
        }}
      >
        신청
      </button>
    )

  const majors = info.departments.filter((d) => d.kind === 'major')

  const otherCount = list && list.length > 1 ? ` (${list.length - 1}건)` : ''
  // 공유 화면 왼쪽 위: 다른 펀딩도 보고 싶을 때 바로 눈에 띄게 [결정 12.11]
  const shareBack = shareOnly && (
    <button type="button" className="share-back" data-testid="share-back" onClick={leaveShare}>
      <span aria-hidden>←</span> 다른 펀딩도 보기{otherCount}
    </button>
  )
  const shareBar = shareOnly && (
    <div className="mt-[12px] flex justify-end max-lg:justify-stretch">
      <button type="button" className="dsu-btn plain max-lg:w-full" data-testid="share-show-all" onClick={leaveShare}>
        모집 중인 다른 펀딩도 보기{otherCount}
      </button>
    </div>
  )

  return (
    <div data-share-only={shareOnly || undefined}>
      {shareBack}
      {!shareOnly && (<>
      <form className={`dsu-filter funding-search ${moreFilters ? 'more-open' : ''}`} onSubmit={runSearch} role="search">
        <label>
          학과
          <select aria-label="학과" className="dsu-input w-[150px]" value={deptId} onChange={(e) => filterBy(setDeptId, e.target.value)}>
            <option value="">전체</option>
            {majors.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          학년
          <select aria-label="학년" className="dsu-input w-[76px]" value={grade} onChange={(e) => filterBy(setGrade, e.target.value)}>
            <option value="">전체</option>
            {[1, 2, 3, 4].map((g) => (
              <option key={g} value={g}>
                {g}학년
              </option>
            ))}
          </select>
        </label>
        <label>
          형태
          <select aria-label="형태" className="dsu-input w-[84px]" value={kind} onChange={(e) => filterBy(setKind, e.target.value)}>
            <option value="">전체</option>
            <option>신설</option>
            <option>재개설</option>
            <option>비교과</option>
          </select>
        </label>
        <label>
          정렬
          <select aria-label="정렬" className="dsu-input w-[92px]" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            <option value="goal">목표순</option>
            <option value="deadline">마감순</option>
            <option value="id">등록순</option>
          </select>
        </label>
        <label className="search-keyword">
          키워드
          <input
            className="dsu-input w-full min-w-0 max-w-[360px]"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="예: LLM, 챗봇, 앱 개발"
            maxLength={100}
            aria-label="검색 키워드"
          />
        </label>
        <button type="submit" className="dsu-btn dark" disabled={searching}>
          {searching ? '검색 중…' : '검색'}
        </button>
        <button type="button" className="dsu-btn plain" onClick={showAll}>
          모집 전체 보기
        </button>
        {newLabel && (
          <button type="button" className="dsu-btn red ml-auto" onClick={onNewFunding}>
            + {newLabel}
          </button>
        )}
        <button type="button" className="filter-more" aria-expanded={moreFilters} onClick={() => setMoreFilters((v) => !v)}>
          {moreFilters ? '조건 접기 ▴' : `학과·학년·형태·정렬 조건${filterCount ? ` (${filterCount}개 적용)` : ''} ▾`}
        </button>
      </form>

      <div className="search-foot">
        {/* 처음 온 사람이 무엇을 쳐야 할지 모를 때: 누르면 그 검색어로 바로 찾는다 */}
        <button type="button" className="search-example" data-testid="search-example" disabled={searching} onClick={() => runSearch(undefined, DEMO_QUERY)}>
          예: <u>{DEMO_QUERY}</u> 로 검색해 보기
        </button>
        <p>
          {info.target_semester} 개설 희망<span className="max-sm:hidden"> · 직전 학기({info.recruit_semester}) 모집</span> · 가상 데이터
        </p>
      </div>

      <div ref={listRef} className="scroll-mt-[88px]" />
      {search ? (
        <SearchResults
          search={search}
          selected={selected}
          onPick={pick}
          applyCell={applyCell}
          newLabel={newLabel}
          onNewFunding={onNewFunding}
        />
      ) : (
        <div className="grid grid-cols-1 gap-x-[16px] lg:grid-cols-[198px_1fr]">
          <div className="hidden lg:block">
            <SectionTitle total={list?.length ?? 0}>펀딩 목록</SectionTitle>
            <div className="dsu-table-wrap list-scroll">
              <table className="dsu-table">
                <thead>
                  <tr>
                    <th>펀딩명</th>
                  </tr>
                </thead>
                <tbody>
                  {list?.map((f) => (
                    <tr
                      key={f.id}
                      className={`clickable ${selectedId === f.id ? 'selected' : ''}`}
                      onClick={() => pick({ type: 'funding', id: f.id })}
                    >
                      <td className="left"><button type="button" className="list-select" onClick={(e) => { e.stopPropagation(); pick({ type: 'funding', id: f.id }) }}>{f.title}</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="min-w-0">
            <SectionTitle total={list?.length ?? 0}>모집 중 펀딩 상세조회</SectionTitle>
            <div className="mobile-fundings">
              {list?.map((f) => <article key={f.id} className={`mobile-funding ${selectedId === f.id ? 'selected' : ''}`} onClick={() => pick({ type: 'funding', id: f.id })}>
                <div className="mobile-funding-meta"><KindText kind={f.kind} /><StatusText f={f} /></div>
                <button type="button" className="mobile-funding-title" onClick={(e) => { e.stopPropagation(); pick({ type: 'funding', id: f.id }) }}>{f.title}</button>
                {f.proposer_role === 'professor' && <span className="dsu-badge">교수 제안</span>}
                <div className="mobile-funding-meta"><span>{formLabel(f)} · {f.grades}</span><DDay f={f} /></div>
                <div className="mobile-funding-actions"><span>신청 <CountText f={f} /></span>{applyCell(f)}</div>
              </article>)}
              {list && list.length === 0 && <Notice>조건에 맞는 모집 중 펀딩이 없습니다.</Notice>}
            </div>
            <div className="dsu-table-wrap list-scroll desktop-fundings">
              <table className="dsu-table sm:min-w-[720px]">
                <thead>
                  <tr>
                    <th>형태</th>
                    <th>펀딩명</th>
                    <th className="max-sm:hidden">희망 형태</th>
                    <th className="max-sm:hidden">권장 학년</th>
                    <th>신청 인원 / 목표</th>
                    <th>마감</th>
                    <th className="max-sm:hidden">상태</th>
                    <th>신청</th>
                  </tr>
                </thead>
                <tbody>
                  {list?.map((f) => (
                    <tr
                      key={f.id}
                      className={`clickable ${selectedId === f.id ? 'selected' : ''}`}
                      onClick={() => pick({ type: 'funding', id: f.id })}
                    >
                      <td>
                        <KindText kind={f.kind} />
                      </td>
                      <td className="left">
                        <button
                          type="button"
                          className="border-0 bg-transparent p-0 text-left text-inherit underline-offset-2 hover:underline"
                          onClick={(e) => {
                            e.stopPropagation()
                            pick({ type: 'funding', id: f.id })
                          }}
                        >
                          {f.title}
                        </button>
                        {f.proposer_role === 'professor' && <span className="dsu-badge ml-1">교수 제안</span>}
                      </td>
                      <td className="max-sm:hidden">{formLabel(f)}</td>
                      <td className="max-sm:hidden">{f.grades}</td>
                      <td>
                        <CountText f={f} />
                      </td>
                      <td>
                        <DDay f={f} />
                      </td>
                      <td className="max-sm:hidden">
                        <StatusText f={f} />
                      </td>
                      <td>{applyCell(f)}</td>
                    </tr>
                  ))}
                  {list && list.length === 0 && (
                    <tr>
                      <td colSpan={8} className="!py-4 text-[#596775]">
                        조건에 맞는 모집 중 펀딩이 없습니다.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <p className="m-0 mt-[7px] text-[12px] text-[#777]">
              ※ 신청은 참여 의향 조사입니다. 펀딩마다 한 번만 신청할 수 있고, 금전 결제는 없습니다.
            </p>
          </div>
        </div>
      )}
      </>)}

      <div ref={messageRef} className="scroll-mt-[88px]" />
      {message && (
        <div
          role={message.kind === 'error' ? 'alert' : 'status'}
          className={`mt-[14px] border px-3 py-[9px] font-bold ${
            message.kind === 'error' ? 'border-[#f0b4bd] bg-[#fff1f3] text-warn' : 'border-[#b9d7ef] bg-[#eef6fd] text-[#1d5f9f]'
          }`}
        >
          {message.text}
        </div>
      )}

      <div ref={detailRef} className="scroll-mt-[88px]">
        {selected && !shareOnly && (
          <button
            type="button"
            className="dsu-btn plain back-to-list"
            onClick={() => listRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
          >
            ↑ 목록으로 돌아가기
          </button>
        )}
        {selected?.type === 'course' && <CourseGuidePanel course={selected.course} />}
        {selected?.type === 'funding' && detail && detail.id === selected.id && (
          <FundingDetailPanel
            detail={detail}
            canApplyRole={isStudent}
            busy={busy}
            onApply={() => act(detail.id, 'apply')}
            onCancel={() => act(detail.id, 'cancel')}
          />
        )}
        {shareOnly && detail && shareBar}
      </div>
    </div>
  )
}

function SearchResults({
  search,
  selected,
  onPick,
  applyCell,
  newLabel,
  onNewFunding,
}: {
  search: SearchResult
  selected: Selected
  onPick: (s: Selected) => void
  applyCell: (f: Funding) => React.ReactNode
  newLabel: string | null
  onNewFunding: () => void
}) {
  const semantic = search.mode === 'semantic'
  return (
    <div>
      <SectionTitle total={search.total} sub={`- "${search.query}"`}>
        검색 결과 · 학습 목표 비교
      </SectionTitle>
      {search.notice && <Notice className="mb-[8px]">※ {search.notice}</Notice>}
      {search.expanded.length > 0 && (
        <p className="m-0 mb-[8px] text-[13px] text-[#555]">
          ※ 같은 말 묶음에 따라 {search.expanded.map((e) => `'${e.word}' → '${e.adds}'`).join(', ')}도 함께 넣어 찾았습니다.
        </p>
      )}
      {search.no_match ? (
        <Notice>
          <b>일치 후보 없음</b>
          <br />
          {semantic
            ? `검색어와 학습 목표가 비슷한(유사도 ${search.threshold.toFixed(2)} 이상) 개설 강의나 펀딩이 없습니다.`
            : '검색어가 들어 있는 개설 강의나 펀딩이 없습니다.'}
          {newLabel === '새 펀딩' && (
            <>
              <br />
              원하는 수업이 없다면 직접 새 펀딩을 열어 같은 수요를 모아 보세요.
              <span className="mt-[8px] block">
                <button type="button" className="dsu-btn red" onClick={onNewFunding}>
                  + 새 펀딩 개설
                </button>
              </span>
            </>
          )}
        </Notice>
      ) : (
        <>
          {/* 좁은 화면(휴대폰)에서는 표 대신 카드로 보여 준다 */}
          <ul className="m-0 list-none border-t border-brand p-0 lg:hidden">
            {search.items.map((item) => {
              const isSelected =
                item.type === 'course'
                  ? selected?.type === 'course' && selected.course.course_id === item.course_id
                  : selected?.type === 'funding' && selected.id === item.id
              const pickIt = () =>
                onPick(item.type === 'course' ? { type: 'course', course: item } : { type: 'funding', id: item.id })
              return (
                <li
                  key={item.type === 'course' ? `c${item.course_id}` : `f${item.id}`}
                  className={`cursor-pointer border-b border-line px-[10px] py-[9px] ${isSelected ? 'bg-sel' : 'bg-white'}`}
                  onClick={pickIt}
                >
                  <div className="flex items-center gap-2">
                    {item.type === 'course' ? (
                      <span className="dsu-badge">개설 강의</span>
                    ) : (
                      <span className="shrink-0 text-[13px]">
                        펀딩 · <KindText kind={item.kind} />
                      </span>
                    )}
                    <b className="min-w-0 flex-1">
                      {item.type === 'course' ? item.name : item.title}
                      {item.type === 'funding' && item.proposer_role === 'professor' && (
                        <span className="dsu-badge ml-1">교수 제안</span>
                      )}
                    </b>
                    <span className="shrink-0 text-right text-[13px] leading-tight">
                      {semantic ? (
                        <>
                          <b className="text-point">{hitLabel(item)}</b>
                          <span className="block text-[11px] text-[#999]">유사도 {item.score.toFixed(2)}</span>
                        </>
                      ) : (
                        <>
                          일치 <b>{item.score.toFixed(2)}</b>
                        </>
                      )}
                    </span>
                  </div>
                  <p className="m-0 mt-[4px] text-[13px]">{item.goals}</p>
                  <div className="mt-[6px] flex items-center justify-between gap-2">
                    {item.type === 'course' ? (
                      <>
                        <span className="text-[12px] text-[#777]">이번 학기 개설 강의</span>
                        <button
                          type="button"
                          className="dsu-btn plain"
                          onClick={(e) => {
                            e.stopPropagation()
                            pickIt()
                          }}
                        >
                          수강신청 안내
                        </button>
                      </>
                    ) : (
                      <>
                        <span className="text-[13px]">
                          <CountText f={item} /> · <DDay f={item} />
                        </span>
                        {applyCell(item)}
                      </>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
          <div className="dsu-table-wrap max-lg:hidden">
            <table className="dsu-table min-w-[860px]">
              <thead>
                <tr>
                  <th>구분</th>
                  <th>강의 · 펀딩명</th>
                  <th>학습 목표</th>
                  <th>{semantic ? '유사도' : '단어 일치'}</th>
                  <th>신청 인원 / 목표</th>
                  <th>마감</th>
                  <th>안내</th>
                </tr>
              </thead>
              <tbody>
                {search.items.map((item) =>
                  item.type === 'course' ? (
                    <tr
                      key={`c${item.course_id}`}
                      className={`clickable ${
                        selected?.type === 'course' && selected.course.course_id === item.course_id ? 'selected' : ''
                      }`}
                      onClick={() => onPick({ type: 'course', course: item })}
                    >
                      <td>
                        <span className="dsu-badge">개설 강의</span>
                      </td>
                      <td className="left whitespace-nowrap font-bold">{item.name}</td>
                      <td className="left text-[13px]">{item.goals}</td>
                      <td className="whitespace-nowrap font-bold">
                        {semantic && <span className="mr-1 text-[13px] text-point">{hitLabel(item)}</span>}
                        {item.score.toFixed(2)}
                      </td>
                      <td className="text-[#999]">-</td>
                      <td className="text-[#999]">-</td>
                      <td>
                        <button
                          type="button"
                          className="dsu-btn plain"
                          onClick={(e) => {
                            e.stopPropagation()
                            onPick({ type: 'course', course: item })
                          }}
                        >
                          수강신청 안내
                        </button>
                      </td>
                    </tr>
                  ) : (
                    <tr
                      key={`f${item.id}`}
                      className={`clickable ${selected?.type === 'funding' && selected.id === item.id ? 'selected' : ''}`}
                      onClick={() => onPick({ type: 'funding', id: item.id })}
                    >
                      <td className="whitespace-nowrap">
                        펀딩 · <KindText kind={item.kind} />
                      </td>
                      <td className="left whitespace-nowrap font-bold">
                        {item.title}
                        {item.proposer_role === 'professor' && <span className="dsu-badge ml-1">교수 제안</span>}
                      </td>
                      <td className="left text-[13px]">{item.goals}</td>
                      <td className="whitespace-nowrap font-bold">
                        {semantic && <span className="mr-1 text-[13px] text-point">{hitLabel(item)}</span>}
                        {item.score.toFixed(2)}
                      </td>
                      <td>
                        <CountText f={item} />
                      </td>
                      <td>
                        <DDay f={item} />
                      </td>
                      <td>{applyCell(item)}</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
          <p className="m-0 mt-[7px] flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-[#777]">
            {/* PC: 기준값까지 한 줄로. 휴대폰: 짧게 쓰고 기준은 '유사도 기준 보기'에 */}
            <span className="max-lg:hidden">
              ※{' '}
              {semantic
                ? `AI 의미 검색(bge-m3): 검색어와 학습 목표의 유사도가 ${search.threshold.toFixed(2)} 이상인 후보를 표시합니다. 0.70 이상은 '많이 비슷', 0.60 이상은 '비슷', 그 아래는 '일부 겹침'입니다. 그 밖에 '단어 일치'는 기준에는 못 미치지만 검색어가 이름·키워드에 그대로 있는 후보입니다.`
                : '키워드 검색: 검색어의 단어가 들어 있는 후보를 표시합니다.'}{' '}
              {newLabel === '새 펀딩' && '맞는 강의는 수강신청으로, 맞는 펀딩은 신청으로, 맞는 후보가 없으면'}
            </span>
            <span className="lg:hidden">
              ※ {semantic ? 'AI가 검색어와 학습 목표의 뜻을 비교했습니다.' : '키워드 검색: 검색어의 단어가 들어 있는 후보입니다.'}{' '}
              {newLabel === '새 펀딩' && '맞는 후보가 없으면'}
            </span>
            {newLabel === '새 펀딩' && (
              <button type="button" className="dsu-btn line !h-[22px] !px-2 !text-[12px]" onClick={onNewFunding}>
                + 새 펀딩
              </button>
            )}
          </p>
          {semantic && (
            <details className="score-help lg:hidden">
              <summary>유사도 기준 보기</summary>
              AI 의미 검색(bge-m3): 검색어와 학습 목표의 유사도가 {search.threshold.toFixed(2)} 이상인 후보를 표시합니다. 0.70 이상은
              '많이 비슷', 0.60 이상은 '비슷', 그 아래는 '일부 겹침'입니다. '단어 일치'는 기준에는 못 미치지만 검색어가 이름·키워드에
              그대로 있는 후보입니다. 이미 열린 개설 강의를 먼저 보여 줘, 같은 수업을 새로 요청하지
              않게 합니다.
            </details>
          )}
        </>
      )}
    </div>
  )
}
