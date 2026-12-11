import { useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { api, type Advisory, type BlockDetail, type Draft, type FundingDetail, type Professor, type SearchResult } from '../../api'
import { SyllabusSheet } from '../../components/SyllabusSheet'
import { AdvisoryBox, BlockNotice, errorParts, LiveFindings, useLiveCheck } from '../../components/moderation'
import { CountText, DDay, KindText, Notice, SectionTitle } from '../../components/ui'
import { useSession } from '../../session'

const MAX_KEYWORDS = 6

/**
 * 새 펀딩 개설 (교수 계정은 주제 등록) [기획서 ③ 새 펀딩 개설] [기획서 ⑥ 교수 활용]
 * 키워드 → 비슷한 강의·펀딩 먼저 확인 → AI 초안(제목·설명·계획서) → 개설자가 수정 → 희망 교수 후보 → 게시
 * 배치는 docs/screenshots/예시_강의펀딩_투표개설.png 의 줄 구성을 따른다.
 */
export function NewFundingTab({
  onOpenSearch,
  onCreated,
}: {
  onOpenSearch: (query: string) => void
  onCreated: (fundingId: number, message: string) => void
}) {
  const { info, user } = useSession()
  // 학교 AX 모델은 생각하는 글을 먼저 써서 초안에 20~30초 걸린다 (측정) → 기다릴 시간을 미리 알려 준다
  const slowAi = Boolean(info.ai_models?.slow)
  const isProfessor = user.role === 'professor'
  const what = isProfessor ? '주제 등록' : '펀딩 개설'

  const [keywords, setKeywords] = useState<string[]>([])
  const [keywordInput, setKeywordInput] = useState('')
  const [form, setForm] = useState<'정규' | '비교과'>('정규')
  const [category, setCategory] = useState<'전공' | '교양'>('전공')
  const [deptId, setDeptId] = useState('')
  const [gradeMin, setGradeMin] = useState(2)
  const [gradeMax, setGradeMax] = useState(3)

  const [similar, setSimilar] = useState<SearchResult | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [goals, setGoals] = useState('')
  const [plan, setPlan] = useState<string[]>([])
  const [drafting, setDrafting] = useState(false)
  const [fullPlan, setFullPlan] = useState(false) // 자세히 보기: 학교 수업계획서와 같은 순서

  const [professors, setProfessors] = useState<Professor[]>([])
  const [allProfs, setAllProfs] = useState(false) // 추천이 있으면 추천·고른 교수만 먼저 보여 준다
  const [picked, setPicked] = useState<number[]>([])

  const [busy, setBusy] = useState(false)
  const [advisory, setAdvisory] = useState<Advisory | null>(null)
  const [error, setError] = useState<{ message: string; detail: BlockDetail | null } | null>(null)

  const majors = info.departments.filter((d) => d.kind === 'major')
  const keywordText = keywords.join(' ')
  // 키워드와 입력 중인 낱말까지 실시간으로 점검한다 (초안을 만들기 전에도 표시)
  const findings = useLiveCheck([keywordText, keywordInput, title, description, goals, ...plan].join('\n'))

  // 키워드를 넣는 즉시 비슷한 개설 강의·펀딩·교수 제안을 먼저 보여 준다 (중복 개설 방지) [결정]
  useEffect(() => {
    if (!keywordText) {
      setSimilar(null)
      return
    }
    let alive = true
    const timer = setTimeout(() => {
      api
        .search(keywordText)
        .then((res) => alive && setSimilar(res))
        .catch(() => alive && setSimilar(null))
    }, 400)
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [keywordText])

  // 희망 교수 후보: 초안이 생기면 전공 분야가 가까운 순으로 추천
  const professorQuery = draft ? `${title} ${goals} ${keywordText}` : ''
  useEffect(() => {
    if (!draft) return
    let alive = true
    api
      .professors(professorQuery)
      .then((res) => alive && setProfessors(res.items))
      .catch(() => undefined)
    return () => {
      alive = false
    }
    // 초안을 새로 만들 때만 다시 추천한다 (글자를 고칠 때마다 부르지 않는다)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft])

  const similarItems = useMemo(() => {
    if (!similar) return []
    // 교수 제안 → 개설 강의 → 학생 펀딩 순으로 보여 준다
    const rank = (i: SearchResult['items'][number]) =>
      i.type === 'funding' && i.proposer_role === 'professor' ? 0 : i.type === 'course' ? 1 : 2
    // '단어 일치'로만 붙은 후보(유사도는 기준 미만)는 뺀다: 여기는 "이미 비슷한 것이 있으니 새로 열지 말라"는 경고라서
    // 학습 목표가 실제로 비슷한 후보만 근거로 삼는다 [기획서 ④ 일치 후보 없음] [결정 12.6]
    const items = similar.mode === 'semantic' ? similar.items.filter((i) => i.matched.length === 0) : similar.items
    return [...items].sort((a, b) => rank(a) - rank(b) || b.score - a.score)
  }, [similar])

  const addKeyword = () => {
    const parts = keywordInput
      .split(/[,，·]/)
      .map((k) => k.trim().replace(/\s+/g, ' '))
      .filter(Boolean)
    if (parts.length === 0) return
    setKeywords((prev) => [...prev, ...parts.filter((k) => !prev.includes(k))].slice(0, MAX_KEYWORDS))
    setKeywordInput('')
  }
  const onKeywordKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault()
      addKeyword()
    }
  }

  const input = () => ({
    keywords,
    form,
    category: form === '정규' ? category : null,
    department_id: form === '정규' && category === '전공' && deptId ? Number(deptId) : null,
    grade_min: Math.min(gradeMin, gradeMax),
    grade_max: Math.max(gradeMin, gradeMax),
  })

  const makeDraft = async () => {
    setDrafting(true)
    setError(null)
    setAdvisory(null)
    try {
      const d = await api.draft(input())
      setDraft(d)
      setTitle(d.title)
      setDescription(d.description)
      setGoals(d.goals)
      setPlan(d.plan.map((p) => p.topic))
      setPicked([])
    } catch (e) {
      setError(errorParts(e))
    } finally {
      setDrafting(false)
    }
  }

  const submit = async (confirm: boolean) => {
    if (!draft) return
    setBusy(true)
    setError(null)
    try {
      const res = await api.createFunding({
        ...input(),
        title,
        description,
        goals,
        plan: plan.map((topic) => ({ topic })),
        professor_ids: picked,
        plan_source: draft.source,
        confirm,
      })
      if (res.status === 'advisory' && res.advisory) {
        setAdvisory(res.advisory)
      } else if (res.funding) {
        onCreated(
          res.funding.id,
          (res.message ?? '펀딩을 열었습니다.') +
            (res.ai_checked === false ? ' (AI 표현 점검은 지금 쉬는 중이라 서버 규칙만 확인했습니다.)' : ''),
        )
      }
    } catch (e) {
      setAdvisory(null)
      setError(errorParts(e))
    } finally {
      setBusy(false)
    }
  }

  const needDept = form === '정규' && category === '전공' && !deptId
  const canDraft = keywords.length > 0 && !needDept && !drafting
  const canSubmit = !!draft && title.trim().length >= 2 && description.trim().length >= 5 && goals.trim().length >= 5 && plan.every((p) => p.trim()) && !busy
  // 버튼이 꺼져 있을 때 무엇을 하면 켜지는지 알려 준다
  const actionHint = drafting || busy
    ? null
    : !draft
      ? keywords.length === 0
        ? `키워드를 1개 이상 넣으면 'AI 초안 생성'을 누를 수 있습니다. '${what}'은 초안을 만든 뒤에 켜집니다.`
        : needDept
          ? `관련 학과를 고르면 'AI 초안 생성'을 누를 수 있습니다. '${what}'은 초안을 만든 뒤에 켜집니다.`
          : `'AI 초안 생성'을 눌러 주세요. '${what}'은 초안을 만든 뒤에 켜집니다.`
      : !canSubmit
        ? `펀딩명(2자 이상)·학습 목표·설명·계획서 칸을 모두 채우면 '${what}'을 누를 수 있습니다.`
        : null
  const unit = form === '비교과' ? '회' : '주'
  // 자세히 보기용: 지금 편집 중인 내용을 펀딩 상세와 같은 모양으로 묶는다 (서버에 보내지 않는다)
  const previewDept = majors.find((d) => String(d.id) === deptId)?.name
  const previewDetail = {
    title: title || '(펀딩명 없음)',
    form,
    category: form === '정규' ? category : null,
    kind: '신설·재개설은 게시할 때 서버가 구분',
    grades: gradeMin === gradeMax ? `${gradeMin}학년` : `${Math.min(gradeMin, gradeMax)}~${Math.max(gradeMin, gradeMax)}학년`,
    professors: professors.filter((p) => picked.includes(p.id)).map((p) => ({ name: p.name, field: p.field })),
    goals,
    description,
    keywords,
    target_semester: info.target_semester,
    review_department: form === '비교과' ? '비교과 운영 부서' : category === '교양' ? '교양 담당 부서' : (previewDept ?? '관련 학과'),
    syllabus: {
      version: 1,
      format: draft?.format ?? '',
      unit: form === '비교과' ? '회차' : '주',
      items: plan.map((topic, i) => ({ no: i + 1, topic })),
      source: draft?.source ?? 'template',
      note: null,
      changes: [],
      disclaimer: '계획서는 초안입니다. 담당 교수와 학교가 확정합니다.',
    },
  } as unknown as FundingDetail
  const togglePick = (id: number) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : prev.length >= 3 ? prev : [...prev, id]))
  const pill = (on: boolean) =>
    `rounded border px-[14px] py-[3px] text-[13px] ${on ? 'border-[#60788b] bg-[#edf3f7] font-bold text-[#344e62]' : 'border-[#bbb] bg-white'}`

  return (
    <div className="funding-editor">
      <SectionTitle>{isProfessor ? '교수 주제 등록' : '새 펀딩 개설'}</SectionTitle>
      <ol className="editor-steps" aria-label="작성 순서">
        <li className={!draft ? 'current' : ''}>1. 키워드와 희망 조건 입력</li>
        <li className={draft ? 'current' : ''}>2. AI 초안 확인·수정</li>
        <li>3. {isProfessor ? '주제 등록' : '펀딩 개설'}</li>
      </ol>
      <table className="dsu-detail">
        <tbody>
          <tr>
            <th>키워드</th>
            <td>
              <div className="flex flex-wrap items-center gap-[6px]">
                {keywords.map((k) => (
                  <span key={k} className="dsu-chip inline-flex items-center gap-2">
                    {k}
                    <button
                      type="button"
                      aria-label={`${k} 지우기`}
                      className="border-0 bg-transparent px-1 text-[16px] leading-none text-[#52606c]"
                      onClick={() => setKeywords((prev) => prev.filter((x) => x !== k))}
                    >
                      ×
                    </button>
                  </span>
                ))}
                {keywords.length < MAX_KEYWORDS && (
                  <>
                    <input
                      className="dsu-input w-[190px]"
                      value={keywordInput}
                      onChange={(e) => setKeywordInput(e.target.value)}
                      onKeyDown={onKeywordKey}
                      placeholder="예: LLM, 챗봇, 앱 개발"
                      maxLength={40}
                      aria-label="키워드 입력"
                    />
                    <button type="button" className="dsu-btn plain" onClick={addKeyword} disabled={!keywordInput.trim()}>
                      + 키워드 추가
                    </button>
                  </>
                )}
              </div>
              <p className="m-0 mt-[5px] text-[12px] text-[#777]">
                ※ {isProfessor ? '구상 중인 강의' : '듣고 싶은 수업'}의 핵심 낱말을 1~{MAX_KEYWORDS}개 넣어 주세요. 쉼표나 Enter로 추가합니다.
              </p>
            </td>
          </tr>
          <tr>
            <th>희망 형태</th>
            <td>
              <div className="flex flex-wrap items-center gap-[6px]">
                {(['정규', '비교과'] as const).map((f) => (
                  <button key={f} type="button" aria-pressed={form === f} className={pill(form === f)} onClick={() => setForm(f)}>
                    {f === '정규' ? '정규 강의' : '비교과 프로그램'}
                  </button>
                ))}
                <span className="text-[12px] text-[#777]">
                  계획서 형식: {form === '정규' ? '정규 15주' : '비교과 회차형'} · 신설/재개설은 게시할 때 서버가 교육과정과 대조해 구분합니다
                </span>
              </div>
            </td>
          </tr>
          {form === '정규' && (
            <tr>
              <th>이수구분</th>
              <td>
                <div className="flex flex-wrap items-center gap-[6px]">
                  {(['전공', '교양'] as const).map((c) => (
                    <button key={c} type="button" aria-pressed={category === c} className={pill(category === c)} onClick={() => setCategory(c)}>
                      {c}
                    </button>
                  ))}
                  {category === '전공' && (
                    <label className="ml-2 inline-flex items-center gap-[6px] font-bold">
                      관련 학과
                      <select aria-label="관련 학과" className="dsu-input w-[160px]" value={deptId} onChange={(e) => setDeptId(e.target.value)}>
                        <option value="">선택</option>
                        {majors.map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <span className="text-[12px] text-[#777]">
                    검토 부서: {category === '전공' ? '해당 학과' : '교양 담당 부서'}
                  </span>
                </div>
              </td>
            </tr>
          )}
          <tr>
            <th>권장 학년</th>
            <td>
              <select aria-label="권장 학년 시작" className="dsu-input w-[100px] lg:w-[76px]" value={gradeMin} onChange={(e) => setGradeMin(Number(e.target.value))}>
                {[1, 2, 3, 4].map((g) => (
                  <option key={g} value={g}>
                    {g}학년
                  </option>
                ))}
              </select>
              <span className="mx-2">~</span>
              <select aria-label="권장 학년 끝" className="dsu-input w-[100px] lg:w-[76px]" value={gradeMax} onChange={(e) => setGradeMax(Number(e.target.value))}>
                {[1, 2, 3, 4].map((g) => (
                  <option key={g} value={g}>
                    {g}학년
                  </option>
                ))}
              </select>
            </td>
          </tr>
          <tr>
            <th>
              비슷한 강의
              <br />· 펀딩
            </th>
            <td>
              {!keywordText ? (
                <span className="text-[13px] text-[#777]">키워드를 넣으면 이미 있는 개설 강의와 펀딩을 먼저 찾아 드립니다.</span>
              ) : !similar ? (
                <span className="text-[13px] text-[#777]">찾는 중…</span>
              ) : similarItems.length === 0 ? (
                <span className="text-[13px] text-[#263340]">
                  <b>일치 후보 없음</b> — 비슷한 개설 강의나 펀딩이 없습니다. 새로 열어 수요를 모아 보세요.
                </span>
              ) : (
                <>
                  <p className="m-0 mb-[6px] text-[13px] font-bold text-warn">
                    이미 비슷한 강의·펀딩이 있습니다. 학습 목표가 같다면 새로 열지 말고 그쪽을 이용해 주세요.
                  </p>
                  <ul className="m-0 list-none space-y-[4px] p-0">
                    {similarItems.map((i) =>
                      i.type === 'course' ? (
                        <li key={`c${i.course_id}`} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px]">
                          <span className="dsu-badge">개설 강의</span>
                          <b>{i.name}</b>
                          <span className="text-[#666]">{i.goals}</span>
                          <span className="text-[#777]">→ 수강신청 기간에 수강신청 메뉴에서 신청</span>
                        </li>
                      ) : (
                        <li key={`f${i.id}`} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px]">
                          <span>
                            {i.proposer_role === 'professor' ? <span className="dsu-badge">교수 제안</span> : '펀딩'} ·{' '}
                            <KindText kind={i.kind} />
                          </span>
                          <b>{i.title}</b>
                          <span className="text-[#666]">{i.goals}</span>
                          <span>
                            <CountText f={i} /> · <DDay f={i} />
                          </span>
                        </li>
                      ),
                    )}
                  </ul>
                  <button type="button" className="dsu-btn plain mt-[8px]" onClick={() => onOpenSearch(keywordText)}>
                    펀딩 찾기에서 비교하고 신청하기
                  </button>
                </>
              )}
            </td>
          </tr>
          {draft && (
            <>
              <tr>
                <th>
                  제안글 초안
                  <br />
                  <span className="text-[12px] font-normal">(고쳐 쓸 수 있음)</span>
                </th>
                <td>
                  <div className="border border-line bg-[#fafafa] px-3 py-[10px]">
                    <p className="m-0 mb-[8px] flex flex-wrap items-center gap-2 text-[12px] text-[#666]">
                      <span className="dsu-badge">
                        {draft.source === 'ai' ? 'AI 초안' : '기본 양식'}
                      </span>
                      {draft.source === 'ai' ? `AI가 ${(draft.ms / 1000).toFixed(1)}초 만에 만든 초안입니다.` : draft.notice}
                      <span className="ml-auto">※ 게시 전 내용을 확인·수정하세요</span>
                    </p>
                    {draft.source === 'ai' && draft.notice && (
                      <p className="m-0 mb-[8px] text-[12px] text-warn" role="status" data-testid="draft-unsure">
                        ※ {draft.notice}
                      </p>
                    )}
                    <label className="mb-[6px] flex items-center gap-2">
                      <span className="w-[64px] shrink-0 font-bold">펀딩명</span>
                      <input className="dsu-input min-w-0 flex-1" value={title} maxLength={40} onChange={(e) => setTitle(e.target.value)} aria-label="펀딩명" />
                    </label>
                    <label className="mb-[6px] flex items-start gap-2">
                      <span className="w-[64px] shrink-0 pt-[4px] font-bold">학습 목표</span>
                      <textarea className="dsu-input auto-grow min-w-0 flex-1 resize-y !py-[5px]" value={goals} maxLength={300} onChange={(e) => setGoals(e.target.value)} aria-label="학습 목표" />
                    </label>
                    <label className="flex items-start gap-2">
                      <span className="w-[64px] shrink-0 pt-[4px] font-bold">설명</span>
                      <textarea className="dsu-input auto-grow min-w-0 flex-1 resize-y !py-[5px]" value={description} maxLength={400} onChange={(e) => setDescription(e.target.value)} aria-label="설명" />
                    </label>
                  </div>
                </td>
              </tr>
              <tr>
                <th>
                  계획서 초안
                  <br />
                  <span className="text-[12px] font-normal">({draft.format})</span>
                </th>
                <td>
                  <ol className="m-0 list-none gap-x-8 p-0 lg:columns-2">
                    {plan.map((topic, i) => (
                      <li key={i} className="mb-[4px] flex break-inside-avoid items-center gap-2">
                        <span className="w-[42px] shrink-0 font-bold text-[#555]">
                          {i + 1}
                          {unit}
                        </span>
                        <input
                          className="dsu-input min-w-0 flex-1"
                          value={topic}
                          maxLength={60}
                          aria-label={`${i + 1}${unit} 내용`}
                          onChange={(e) => setPlan((prev) => prev.map((p, idx) => (idx === i ? e.target.value : p)))}
                        />
                        {form === '비교과' && plan.length > 2 && (
                          <button type="button" className="dsu-btn plain !px-2" aria-label={`${i + 1}회 지우기`} onClick={() => setPlan((prev) => prev.filter((_, idx) => idx !== i))}>
                            −
                          </button>
                        )}
                      </li>
                    ))}
                  </ol>
                  {form === '비교과' && plan.length < 15 && (
                    <button type="button" className="dsu-btn plain mt-[4px]" onClick={() => setPlan((prev) => [...prev, ''])}>
                      + 회차 추가
                    </button>
                  )}
                  <p className="m-0 mt-[6px] text-[12px] text-[#777]">※ 계획서는 초안입니다. 담당 교수와 학교가 확정합니다.</p>
                  <button type="button" className="dsu-btn dark mt-[8px]" aria-expanded={fullPlan} onClick={() => setFullPlan((v) => !v)}>
                    {fullPlan ? '자세히 보기 닫기' : '자세히 보기 (수업계획서 형식)'}
                  </button>
                  {fullPlan && (
                    <div data-testid="draft-sheet">
                      <p className="m-0 mt-[10px] text-[13px] text-[#52606c]">
                        ※ 지금 위 칸에 적힌 내용 그대로, 게시되면 다른 학생과 학교에 이렇게 보입니다. 위 칸을 고치면 바로 바뀝니다.
                      </p>
                      <SyllabusSheet detail={previewDetail} />
                    </div>
                  )}
                </td>
              </tr>
              <tr>
                <th>
                  희망 교수 후보
                  <br />
                  <span className="text-[12px] font-normal">(없으면 생략)</span>
                </th>
                <td>
                  {isProfessor ? (
                    <span className="text-[13px]">
                      <b>{user.name}</b> 교수님이 올리는 주제입니다. 학생 화면에는 '교수 제안'으로 표시됩니다.
                      <br />※ 학과 회의에 올리기 전에 학생 수요를 미리 확인하는 용도입니다. 개설 여부는 학과 회의 등 검토 부서와 학교가 정합니다.
                    </span>
                  ) : (
                    <>
                      {professors.length === 0 && <p className="m-0 text-[13px] text-[#777]">추천 교수를 찾는 중…</p>}
                      <div className="flex flex-wrap gap-[6px]">
                        {professors.filter((p) => allProfs || !professors.some((q) => q.recommended) || p.recommended || picked.includes(p.id)).map((p) => (
                          <button
                            key={p.id}
                            type="button"
                            aria-pressed={picked.includes(p.id)}
                            className={`${pill(picked.includes(p.id))} text-left`}
                            title={p.field ?? undefined}
                            onClick={() => togglePick(p.id)}
                          >
                            {p.name}
                            {p.recommended && <span className="ml-1 text-[11px] text-point">추천</span>}
                            <span className="ml-1 text-[11px] font-normal text-[#777]">{p.field?.split(',')[0]}</span>
                          </button>
                        ))}
                        {professors.some((q) => q.recommended) && (
                          <button type="button" className="dsu-btn plain" onClick={() => setAllProfs((v) => !v)}>
                            {allProfs ? '추천만 보기' : `다른 교수 ${professors.filter((p) => !p.recommended && !picked.includes(p.id)).length}명 더 보기`}
                          </button>
                        )}
                      </div>
                      <p className="m-0 mt-[6px] text-[12px] text-[#777]">
                        ※ 최대 3명. '추천'은 전공 분야가 이 펀딩과 가까운 교수입니다. 담당 교수는 학교가 정하며, 고르지 않아도 됩니다.
                      </p>
                    </>
                  )}
                </td>
              </tr>
            </>
          )}
          <tr>
            <th>모집 · 유의 사항</th>
            <td className="text-[13px]">
              {info.target_semester} 개설 희망 · 직전 학기({info.recruit_semester})에 모집합니다. 마감일은 학교가 정한 모집 마감일을 따릅니다.
              <br />
              {isProfessor ? '교수 주제도 학생 펀딩과 같은 방식으로 신청 인원을 셉니다.' : '개설자도 1표로 셉니다. 금전 결제는 없습니다.'} 학점 인정·수강 대상·담당 교수는 학교가 정합니다.
            </td>
          </tr>
        </tbody>
      </table>

      <LiveFindings findings={findings} />
      {advisory && (
        <AdvisoryBox advisory={advisory} sendLabel="그대로 게시" busy={busy} onEdit={() => setAdvisory(null)} onSendAnyway={() => submit(true)} />
      )}
      {error && <BlockNotice detail={error.detail} message={error.message} />}
      {!draft && (
        <Notice className="mt-[10px] text-[13px]">
          ※ 키워드와 희망 형태를 정한 뒤 <b>AI 초안 생성</b>을 누르면 제목·설명·학습 목표·계획서 초안이 만들어집니다.
          {needDept && ' (전공은 관련 학과를 먼저 골라 주세요.)'}
          <br />※ AI가 응답하지 않으면 기본 양식으로 채워 드리니 직접 고쳐서 게시할 수 있습니다.
        </Notice>
      )}
      {actionHint && (
        <p className="editor-hint" role="status" data-testid="editor-hint">
          ※ {actionHint}
        </p>
      )}
      {drafting && slowAi && (
        <p className="editor-hint" role="status">
          ※ 배포 주소는 학교 서버의 AI({info.ai_models?.llm})로 초안을 씁니다. 답하기 전에 생각을 먼저 하는 모델이라 20~30초쯤 걸립니다.
          늦어지면 기본 양식으로 바꿔 보여 줍니다.
        </p>
      )}
      <div className="editor-actions">
        <button type="button" className={`dsu-btn lg ${draft ? 'plain' : 'red'}`} onClick={makeDraft} disabled={!canDraft}>
          {drafting ? (slowAi ? '학교 AI가 초안을 쓰는 중… (약 30초)' : 'AI 초안 만드는 중…') : draft ? 'AI 초안 다시 생성' : 'AI 초안 생성'}
        </button>
        <button type="button" className="dsu-btn red lg" disabled={!canSubmit} onClick={() => submit(false)}>
          {busy ? '표현 점검 중…' : what}
        </button>
      </div>
    </div>
  )
}
