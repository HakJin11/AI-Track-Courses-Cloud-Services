import { useEffect, useState } from 'react'
import { api, type Advisory, type BlockDetail, type FundingDetail } from '../../api'
import { AdvisoryBox, BlockNotice, LiveFindings, errorParts, useLiveCheck } from '../../components/moderation'
import { Notice } from '../../components/ui'
import { useSession } from '../../session'

const MAX_ASK = 200

/**
 * 내가 연 펀딩 고치기: 받은 의견을 보고 설명·계획서를 고친다 [기획서 ③ 새 펀딩 개설: 개설자가 AI 초안 수정] [결정 12.11]
 *
 * - 고칠 내용을 한두 줄로 적으면 AI가 고친 안을 보여 준다. AI 안은 저장되지 않고, 개설자가 읽고
 *   '수정 내용 반영'을 눌러야 저장된다 (AI는 없는 내용을 지어낼 수 있다).
 * - 펀딩명·학습 목표·희망 형태는 신청자가 보고 신청한 내용이라 바꾸지 않는다. 모집 중에만 고친다.
 */
export function FundingReviser({ fundingId, onClose, onSaved }: { fundingId: number; onClose: () => void; onSaved: (message: string) => void }) {
  const { info } = useSession()
  const [detail, setDetail] = useState<FundingDetail | null>(null)
  const [ask, setAsk] = useState('')
  const [description, setDescription] = useState('')
  const [plan, setPlan] = useState<string[]>([])
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [aiNote, setAiNote] = useState<{ text: string; ok: boolean } | null>(null)
  const [advisory, setAdvisory] = useState<Advisory | null>(null)
  const [error, setError] = useState<{ message: string; detail: BlockDetail | null } | null>(null)
  const askFindings = useLiveCheck(ask)
  const textFindings = useLiveCheck(`${description}\n${plan.join('\n')}`)

  useEffect(() => {
    let alive = true
    api
      .funding(fundingId)
      .then((d) => {
        if (!alive) return
        setDetail(d)
        setDescription(d.description)
        setPlan((d.syllabus?.items ?? []).map((it) => it.topic))
      })
      .catch((e) => alive && setError(errorParts(e)))
    return () => {
      alive = false
    }
  }, [fundingId])

  if (!detail) {
    return (
      <div className="mt-[12px] border border-line bg-[#fafafa] px-3 py-[10px]" aria-label="펀딩 수정">
        {error ? <BlockNotice detail={error.detail} message={error.message} /> : <p className="m-0 text-[#666]">불러오는 중…</p>}
      </div>
    )
  }

  const before = (detail.syllabus?.items ?? []).map((it) => it.topic)
  const unit = detail.syllabus?.unit ?? '주'
  const changedRows = plan.map((t, i) => t.trim() !== (before[i] ?? '').trim())
  const dirty = description.trim() !== detail.description.trim() || changedRows.some(Boolean)
  const canSave = dirty && description.trim().length >= 5 && plan.every((p) => p.trim()) && textFindings.length === 0 && !busy && !asking
  const slow = Boolean(info.ai_models?.slow)

  const askAi = async () => {
    setAsking(true)
    setError(null)
    setAiNote(null)
    setAdvisory(null)
    try {
      const res = await api.reviseDraft(detail.id, ask.trim())
      setDescription(res.description)
      setPlan(res.plan.map((p) => p.topic))
      if (res.source === 'ai' && !res.notice) {
        setAiNote({
          ok: true,
          text: `AI가 ${(res.ms / 1000).toFixed(1)}초 만에 고친 안입니다 (바뀐 곳: ${res.changed.join(', ')}). 아직 저장되지 않았습니다. 읽어 보고 맞으면 '수정 내용 반영'을 눌러 주세요.`,
        })
      } else {
        setAiNote({ ok: false, text: res.notice ?? 'AI가 고치지 못했습니다. 아래 칸에서 직접 고쳐 주세요.' })
      }
    } catch (e) {
      setError(errorParts(e))
    } finally {
      setAsking(false)
    }
  }

  const save = async (confirm: boolean) => {
    setBusy(true)
    setError(null)
    try {
      const res = await api.reviseFunding(detail.id, { description, plan: plan.map((topic) => ({ topic })), confirm })
      if (res.status === 'advisory' && res.advisory) {
        setAdvisory(res.advisory)
      } else {
        onSaved(res.message ?? '수정 내용을 반영했습니다.')
      }
    } catch (e) {
      setAdvisory(null)
      setError(errorParts(e))
    } finally {
      setBusy(false)
    }
  }

  const reset = () => {
    setDescription(detail.description)
    setPlan(before)
    setAiNote(null)
    setAdvisory(null)
    setError(null)
  }

  return (
    <div className="mt-[12px] border border-line bg-[#fafafa] px-3 py-[12px]" aria-label="펀딩 수정" data-testid="reviser">
      <p className="m-0 font-extrabold">
        펀딩 수정 <span className="font-normal text-[#666]">· {detail.title}</span>
      </p>
      <p className="m-0 mt-[2px] text-[12px] leading-[1.6] text-[#666]">
        받은 의견을 보고 <b>설명과 계획서</b>를 고칠 수 있습니다. 모집 중에만 고칠 수 있습니다.
        <br />※ 펀딩명·학습 목표·희망 형태는 신청자가 보고 신청한 내용이라 바꿀 수 없습니다.
        <br />※ AI가 고친 안은 바로 저장되지 않습니다. <b>개설자가 읽어 보고 '수정 내용 반영'을 눌러야</b> 저장됩니다. AI는 사실과 다른
        내용을 쓸 수 있습니다.
      </p>

      <label className="mt-[10px] block text-[13px] font-bold" htmlFor="revise-ask">
        1. 어떻게 고칠지 한두 줄로 적어 주세요 <span className="font-normal text-[#666]">(직접 고치려면 건너뛰어도 됩니다)</span>
      </label>
      <div className="mt-[4px] flex flex-wrap items-start gap-[6px]">
        <textarea
          id="revise-ask"
          className="dsu-input !h-[58px] min-w-[240px] flex-1 resize-y !py-[6px]"
          value={ask}
          disabled={asking || busy}
          maxLength={MAX_ASK}
          onChange={(e) => setAsk(e.target.value)}
          placeholder="예: 11주를 팀 프로젝트 중간 발표로 바꿔 주세요. / 설명에 초보자도 들을 수 있다고 넣어 주세요."
          aria-label="고칠 내용"
        />
        <button
          type="button"
          className="dsu-btn dark max-lg:w-full"
          data-testid="revise-ask-ai"
          disabled={asking || busy || ask.trim().length < 5 || askFindings.length > 0}
          onClick={askAi}
        >
          {asking ? (slow ? '학교 AI가 고치는 중… (약 30초)' : 'AI가 고치는 중…') : 'AI로 고쳐 보기'}
        </button>
      </div>
      <LiveFindings findings={askFindings} />
      {aiNote && (
        <p
          className={`m-0 mt-[6px] border px-3 py-[6px] text-[13px] ${aiNote.ok ? 'border-[#b7d4ea] bg-[#eef6fc] text-[#1d5f9f]' : 'border-line bg-white text-warn'}`}
          role="status"
          data-testid="revise-ai-note"
        >
          {aiNote.text}
        </p>
      )}

      <p className="m-0 mt-[12px] text-[13px] font-bold">2. 고친 내용을 확인해 주세요</p>
      <label className="mt-[6px] block text-[12px] text-[#666]" htmlFor="revise-desc">
        설명 {description.trim() !== detail.description.trim() && <b className="text-brand">· 바뀜</b>}
      </label>
      <textarea
        id="revise-desc"
        className="dsu-input !h-[64px] w-full resize-y !py-[6px]"
        value={description}
        disabled={busy}
        maxLength={400}
        onChange={(e) => setDescription(e.target.value)}
        aria-label="설명"
      />
      {description.trim() !== detail.description.trim() && <p className="m-0 mt-[2px] text-[12px] text-[#777]">기존: {detail.description}</p>}

      <p className="m-0 mt-[8px] text-[12px] text-[#666]">
        계획서 ({detail.syllabus?.format ?? ''}) · 바뀐 {unit}는 빨간 테두리로 표시됩니다
      </p>
      <div className="mt-[4px] grid grid-cols-1 gap-x-[16px] gap-y-[4px] lg:grid-cols-2">
        {plan.map((topic, i) => (
          <div key={i} className="min-w-0">
            <div className="flex items-center gap-[6px]">
              <span className="w-[38px] shrink-0 text-right text-[13px] font-bold">
                {i + 1}
                {unit === '주' ? '주' : '회'}
              </span>
              <input
                className={`dsu-input min-w-0 flex-1 ${changedRows[i] ? '!border-brand' : ''}`}
                value={topic}
                disabled={busy}
                maxLength={60}
                onChange={(e) => setPlan((prev) => prev.map((p, j) => (j === i ? e.target.value : p)))}
                aria-label={`${i + 1}${unit === '주' ? '주' : '회'} 계획`}
              />
            </div>
            {changedRows[i] && <p className="m-0 ml-[44px] text-[12px] text-[#777]">기존: {before[i]}</p>}
          </div>
        ))}
      </div>
      <LiveFindings findings={textFindings} />

      {error && <BlockNotice detail={error.detail} message={error.message} />}
      {advisory && <AdvisoryBox advisory={advisory} sendLabel="그대로 반영" busy={busy} onEdit={() => setAdvisory(null)} onSendAnyway={() => save(true)} />}

      <Notice className="mt-[10px]">
        ※ 반영하면 신청자가 보는 펀딩 상세에 '개설자가 수정함'으로 표시됩니다. 계획서는 초안이며 담당 교수와 학교가 확정합니다.
      </Notice>
      <div className="mt-[8px] flex flex-wrap justify-end gap-[6px]">
        <button type="button" className="dsu-btn plain" disabled={busy} onClick={onClose}>
          닫기
        </button>
        <button type="button" className="dsu-btn plain" disabled={busy || !dirty} onClick={reset}>
          처음대로
        </button>
        {!advisory && (
          <button type="button" className="dsu-btn red" data-testid="revise-save" disabled={!canSave} onClick={() => save(false)}>
            {busy ? '검토 중…' : '수정 내용 반영'}
          </button>
        )}
      </div>
    </div>
  )
}
