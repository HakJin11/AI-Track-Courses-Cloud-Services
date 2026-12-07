import { useEffect, useState, type FormEvent } from 'react'
import { api, type AdminSettings, type DictWord } from '../../api'
import { Notice, SectionTitle } from '../../components/ui'
import { useSession } from '../../session'
import './SettingsTab.css'

const KIND_TITLE = {
  banned: '금칙어',
  allow: '예외 단어 (오탐 방지)',
  topic: '학습 주제 키워드',
  synonym: '같은 말 묶음 (검색어 넓히기)',
} as const
type Kind = keyof typeof KIND_TITLE

const KIND_DESCRIPTION: Record<Kind, string> = {
  banned: '전송을 차단할 표현을 관리합니다.',
  allow: '정상 표현이 잘못 차단되지 않도록 관리합니다.',
  topic: '의견 메시지를 주제별로 집계할 표현입니다.',
  synonym: '검색할 때 관련 표현을 함께 넣어 찾습니다.',
}

/**
 * 관리자: 기준 설정 [기획서 ② 모집·검토 기준] [기획서 ⑥ 정확도 보정]
 * 정규·비교과별 목표 인원, 검색 후보 표시 기준·같은 수요 판정 기준(유사도), 모집 마감일, 금칙어·예외·키워드·같은 말 사전, 학과·운영 부서 목록
 */
export function SettingsTab() {
  const { bump } = useSession()
  const [data, setData] = useState<AdminSettings | null>(null)
  const [goalRegular, setGoalRegular] = useState('20')
  const [goalExtra, setGoalExtra] = useState('20')
  const [threshold, setThreshold] = useState('')
  const [groupThreshold, setGroupThreshold] = useState('')
  const [deadline, setDeadline] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  const [noticeScope, setNoticeScope] = useState<Kind | 'settings'>('settings')
  const [busy, setBusy] = useState<Kind | 'settings' | null>(null)
  const [word, setWord] = useState<Record<Kind, string>>({ banned: '', allow: '', topic: '', synonym: '' })
  const [topicKeywords, setTopicKeywords] = useState('')
  const [synonymAdds, setSynonymAdds] = useState('')
  const [expanded, setExpanded] = useState<Record<Kind, boolean>>({ banned: false, allow: false, topic: false, synonym: false })

  const apply = (s: AdminSettings, resetForm = true) => {
    setData(s)
    if (resetForm) {
    setGoalRegular(String(s.goal_regular))
    setGoalExtra(String(s.goal_extra))
    setThreshold(s.similarity_threshold.toFixed(2))
    setGroupThreshold(s.group_threshold.toFixed(2))
    setDeadline(s.recruit_deadline)
    }
    if (s.message) setNotice(s.message)
  }

  useEffect(() => {
    api
      .settings()
      .then(apply)
      .catch((e: Error) => setNotice(e.message))
  }, [])

  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    setBusy('settings')
    setNoticeScope('settings')
    setNotice(null)
    try {
      apply(
        await api.saveSettings({
          goal_regular: Number(goalRegular),
          goal_extra: Number(goalExtra),
          similarity_threshold: Number(threshold),
          group_threshold: Number(groupThreshold),
          recruit_deadline: deadline,
        }),
      )
      bump() // 목표 인원이 바뀌면 목록·검토 목록도 다시 불러온다
    } catch (err) {
      setNotice((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const addWord = async (kind: Kind) => {
    const value = word[kind].trim()
    if (!value || busy) return
    setBusy(kind)
    setNoticeScope(kind)
    setNotice(null)
    try {
      apply(await api.addWord(kind, value, kind === 'topic' ? topicKeywords : kind === 'synonym' ? synonymAdds : undefined), false)
      setWord((prev) => ({ ...prev, [kind]: '' }))
      if (kind === 'topic') setTopicKeywords('')
      if (kind === 'synonym') setSynonymAdds('')
    } catch (err) {
      setNotice((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const removeWord = async (w: DictWord, kind: Kind) => {
    if (busy) return
    setBusy(kind)
    setNoticeScope(kind)
    setNotice(null)
    try {
      apply(await api.deleteWord(w.id), false)
    } catch (err) {
      setNotice((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  if (!data) return <p className="mt-4 text-[#666]">{notice ?? '불러오는 중입니다…'}</p>
  const usage = data.ai_usage

  return (
    <div className="settings-page">
      {notice && noticeScope === 'settings' && (
        <p role="status" className="m-0 mt-[11px] border border-[#b9d7ef] bg-[#eef6fd] px-3 py-[8px] font-bold text-[#1d5f9f]">
          {notice}
        </p>
      )}

      <SectionTitle>검토 기준</SectionTitle>
      <form onSubmit={save}>
        <table className="dsu-detail settings-criteria">
          <tbody>
            <tr>
              <th>목표 인원</th>
              <td>
                <label className="mr-5 inline-flex items-center gap-2">
                  정규
                  <input aria-label="정규 목표 인원" type="number" min={2} max={500} className="dsu-input w-[70px]" value={goalRegular} onChange={(e) => setGoalRegular(e.target.value)} />
                  명
                </label>
                <label className="inline-flex items-center gap-2">
                  비교과
                  <input aria-label="비교과 목표 인원" type="number" min={2} max={500} className="dsu-input w-[70px]" value={goalExtra} onChange={(e) => setGoalExtra(e.target.value)} />
                  명
                </label>
                <p className="settings-help">※ {data.notes.goal}</p>
              </td>
            </tr>
            <tr>
              <th>유사도란</th>
              <td>
                <p className="m-0 whitespace-pre-line text-[13px] text-[#444]">{data.notes.similarity}</p>
              </td>
            </tr>
            <tr>
              <th>검색 후보 표시 기준</th>
              <td>
                <label className="inline-flex items-center gap-2">
                  검색어와 학습 목표의 유사도
                  <input aria-label="검색 후보 표시 기준" type="number" min={0.1} max={0.95} step={0.01} className="dsu-input w-[76px]" value={threshold} onChange={(e) => setThreshold(e.target.value)} />
                  이상
                </label>
                <p className="settings-help whitespace-pre-line">※ {data.notes.threshold}</p>
              </td>
            </tr>
            <tr>
              <th>같은 수요 판정 기준</th>
              <td>
                <label className="inline-flex items-center gap-2">
                  펀딩끼리의 학습 목표 유사도
                  <input aria-label="같은 수요 판정 기준" type="number" min={0.3} max={0.99} step={0.01} className="dsu-input w-[76px]" value={groupThreshold} onChange={(e) => setGroupThreshold(e.target.value)} />
                  이상
                </label>
                <p className="settings-help whitespace-pre-line">※ {data.notes.group}</p>
              </td>
            </tr>
            <tr>
              <th>모집 마감일</th>
              <td>
                <input aria-label="모집 마감일" type="date" className="dsu-input w-[150px]" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
                <p className="settings-help">※ {data.notes.deadline}</p>
              </td>
            </tr>
          </tbody>
        </table>
        <div className="mt-[10px] flex justify-end">
          <button type="submit" className="dsu-btn red lg" disabled={busy !== null}>
            {busy === 'settings' ? '저장 중…' : '기준 저장'}
          </button>
        </div>
      </form>

      <SectionTitle>사전 관리</SectionTitle>
      <p className="settings-help settings-dictionary-intro">필요한 사전을 펼쳐 확인하세요. 단어 추가·삭제는 즉시 반영됩니다.</p>
      <div className="settings-dictionaries">
        {(Object.keys(KIND_TITLE) as Kind[]).map((kind) => {
          const paired = kind === 'topic' || kind === 'synonym'
          const wordLabel = kind === 'topic' ? '학습 주제' : kind === 'synonym' ? '입력된 검색어' : '단어'
          const extraLabel = kind === 'topic' ? '이 주제로 집계할 표현' : '함께 찾을 말'
          return (
            <details
              key={kind}
              className="settings-dictionary"
              aria-label={KIND_TITLE[kind]}
              open={expanded[kind]}
              onToggle={(e) => {
                const open = e.currentTarget.open
                setExpanded((prev) => prev[kind] === open ? prev : { ...prev, [kind]: open })
              }}
            >
              <summary>
                <span className="settings-dictionary-heading">
                  <span className="settings-dictionary-title">
                    {KIND_TITLE[kind]}
                    <span className="settings-dictionary-count">{data.dictionary[kind].length}개</span>
                  </span>
                  <span className="settings-dictionary-description">{KIND_DESCRIPTION[kind]}</span>
                </span>
                <span className="settings-disclosure" aria-hidden="true">{expanded[kind] ? '접기 −' : '펼치기 +'}</span>
              </summary>
              <div className="settings-dictionary-content">
                <div className="settings-dictionary-list" role="region" aria-label={`${KIND_TITLE[kind]} 목록`} tabIndex={0}>
                {data.dictionary[kind].length === 0 ? (
                  <p className="settings-empty">등록된 항목이 없습니다. 아래에서 추가해 주세요.</p>
                ) : paired ? (
                  <table className="settings-dictionary-table">
                    <thead>
                      <tr><th scope="col">{wordLabel}</th><th scope="col">{extraLabel}</th><th scope="col">관리</th></tr>
                    </thead>
                    <tbody>
                      {data.dictionary[kind].map((w) => (
                        <tr key={w.id}>
                          <th scope="row">{w.word}</th>
                          <td>{w.extra}</td>
                          <td><button type="button" className="dsu-btn plain settings-delete" disabled={busy !== null} aria-label={`${w.word} 삭제`} onClick={() => removeWord(w, kind)}>삭제</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <ul className="settings-word-list">
                    {data.dictionary[kind].map((w) => (
                      <li key={w.id}>
                        <span>{w.word}</span>
                        <button type="button" className="dsu-btn plain settings-delete" disabled={busy !== null} aria-label={`${w.word} 삭제`} onClick={() => removeWord(w, kind)}>삭제</button>
                      </li>
                    ))}
                  </ul>
                )}
                </div>
                <form className={`settings-add-form ${paired ? 'paired' : ''}`} onSubmit={(e) => { e.preventDefault(); void addWord(kind) }}>
                  <label>
                    <span>{wordLabel}</span>
                    <input
                      className="dsu-input"
                      value={word[kind]}
                      maxLength={40}
                      required
                      placeholder={kind === 'topic' ? '예: RAG 실습' : kind === 'synonym' ? '예: 제미나이' : '추가할 단어 입력'}
                      aria-label={`${KIND_TITLE[kind]} 추가`}
                      onChange={(e) => setWord((prev) => ({ ...prev, [kind]: e.target.value }))}
                    />
                  </label>
                  {paired && (
                    <label className="settings-extra-field">
                      <span>{extraLabel}</span>
                      <input
                        className="dsu-input"
                        value={kind === 'topic' ? topicKeywords : synonymAdds}
                        maxLength={300}
                        required
                        placeholder={kind === 'topic' ? '쉼표로 구분해 입력' : '예: LLM, 챗봇'}
                        aria-label={kind === 'topic' ? '주제 키워드' : '함께 찾을 말'}
                        onChange={(e) => kind === 'topic' ? setTopicKeywords(e.target.value) : setSynonymAdds(e.target.value)}
                      />
                    </label>
                  )}
                  <button type="submit" className="dsu-btn dark" disabled={busy !== null}>{busy === kind ? '처리 중…' : '추가'}</button>
                </form>
                {notice && noticeScope === kind && <p role="status" className="settings-feedback">{notice}</p>}
                <p className="settings-help">
                  {kind === 'banned' && '※ 기본 형태만 넣으면 초성·띄어쓰기·특수문자·숫자를 섞은 우회 표기도 함께 잡습니다.'}
                  {kind === 'allow' && '※ 금칙어 글자가 우연히 들어 있는 정상 표현입니다. 오탐 신고를 받아들이면 여기에 추가됩니다.'}
                  {kind === 'topic' && '※ 의견 메시지에서 이 표현을 쓴 학생 수를 주제별 언급 인원으로 셉니다.'}
                  {kind === 'synonym' && '※ 검색어에 왼쪽 말이 나오면 오른쪽 말을 덧붙여 찾습니다. 제품 이름이나 줄임말처럼 학습 목표 문장에 잘 안 나오는 말을 넣습니다.'}
                </p>
              </div>
            </details>
          )
        })}
      </div>

      <SectionTitle total={data.departments.length}>학과 · 운영 부서 목록</SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table">
          <thead>
            <tr>
              <th>구분</th>
              <th>이름</th>
              <th>검토 대상</th>
            </tr>
          </thead>
          <tbody>
            {data.departments.map((d) => (
              <tr key={d.id}>
                <td>{d.kind}</td>
                <td className="left">{d.name}</td>
                <td className="left">{d.kind === '전공 학과' ? '이 학과의 전공 펀딩' : d.kind === '교양 담당 부서' ? '교양 펀딩' : '비교과 펀딩'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Notice className="mt-[10px] text-[13px]">
        ※ {data.notes.departments}
        <br />※ AI 사용량(서버를 켠 뒤): 의미 검색 {usage.embed_calls ?? 0}회 · {usage.embed_tokens ?? 0}토큰 / 글 생성 {usage.llm_calls ?? 0}회 ·{' '}
        {(usage.llm_prompt_tokens ?? 0) + (usage.llm_completion_tokens ?? 0)}토큰. 외부 AI API는 쓰지 않습니다.
      </Notice>
    </div>
  )
}
