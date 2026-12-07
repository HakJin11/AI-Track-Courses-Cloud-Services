import { useState } from 'react'
import { api, type Advisory, type BlockDetail, type FundingDetail } from '../../api'
import { AdvisoryBox, BlockNotice, errorParts, LiveFindings, useLiveCheck } from '../../components/moderation'
import { useSession } from '../../session'

const MAX = 300

/** 신청자 → 개설자 익명 의견 메시지 (공개 댓글이 아니다) [기획서 ③ 의견 메시지] */
export function MessageComposer({ detail, onClose, onSendingChange }: { detail: FundingDetail; onClose: () => void; onSendingChange: (sending: boolean) => void }) {
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const [sent, setSent] = useState<string | null>(null)
  const [advisory, setAdvisory] = useState<Advisory | null>(null)
  const [error, setError] = useState<{ message: string; detail: BlockDetail | null } | null>(null)
  const findings = useLiveCheck(body)
  const { info } = useSession()
  const model = info.ai_models?.llm

  const send = async (confirm: boolean) => {
    setBusy(true)
    onSendingChange(true)
    setError(null)
    setSent(null)
    try {
      const res = await api.sendMessage(detail.id, body, confirm)
      if (res.status === 'advisory' && res.advisory) {
        setAdvisory(res.advisory)
      } else {
        setAdvisory(null)
        setSent(
          '표현 점검 통과 · ' +
            (res.message ?? '개설자에게 익명으로 전달했습니다.') +
            ' 여러 명이 함께 말한 주제는 계획서 초안을 갱신할 때 근거로 씁니다.' +
            (res.ai_checked === false ? ' (AI 표현 점검은 지금 쉬는 중이라 서버 규칙만 확인했습니다.)' : ''),
        )
        setBody('')
      }
    } catch (e) {
      setAdvisory(null)
      setError(errorParts(e))
    } finally {
      setBusy(false)
      onSendingChange(false)
    }
  }

  return (
    <div className="mt-[12px] border border-line bg-[#fafafa] px-3 py-[10px]" aria-label="개설자에게 메시지">
      <p className="m-0 font-extrabold">개설자에게 메시지</p>
      <p className="m-0 mt-[2px] text-[12px] text-[#666]">
        이 수업에서 바라는 내용을 개설자에게 <b>익명</b>으로 보냅니다. 학교에는 원문 대신 주제별 요약과 언급 인원만 전달됩니다.
        <br />※ 보내기를 누르면 먼저 검토합니다. 금칙어·욕설·연락처는 차단하고, 비방으로 보이면 고치도록 안내한 뒤 전달합니다.
        <br />※ 개설자가 신고한 메시지는 학교(관리자)가 원문과 보낸 사람을 확인할 수 있습니다.
      </p>
      <textarea
        className="dsu-input mt-[8px] !h-[70px] w-full resize-y !py-[6px]"
        value={body}
        disabled={busy}
        maxLength={MAX}
        onChange={(e) => {
          setBody(e.target.value)
          setAdvisory(null)
          setSent(null)
          setError(null) // 고치기 시작하면 지난 차단 안내 대신 입력 중 검사를 보여 준다
        }}
        placeholder="예: 배포 실습을 한 주 더 늘려 주시면 좋겠습니다."
        aria-label="메시지 내용"
      />
      {!error && <LiveFindings findings={findings} />}
      {advisory && (
        <AdvisoryBox
          advisory={advisory}
          sendLabel="그대로 보내기"
          busy={busy}
          onEdit={() => setAdvisory(null)}
          onSendAnyway={() => send(true)}
        />
      )}
      {busy && (
        <p role="status" className="m-0 mt-[8px] border border-line bg-white px-3 py-[8px] text-[13px] font-bold text-[#555]">
          금칙어·욕설·비방 표현인지 검토 중입니다…
          <span className="ml-1 font-normal text-[#777]">(서버 규칙 → AI{model ? ` ${model}` : ''} 문맥 검토 → 통과하면 전송)</span>
        </p>
      )}
      {error && <BlockNotice detail={error.detail} message={error.message} />}
      {sent && (
        <p role="status" className="m-0 mt-[8px] border border-[#b9d7ef] bg-[#eef6fd] px-3 py-[8px] font-bold text-[#1d5f9f]">
          {sent}
        </p>
      )}
      <div className="mt-[8px] flex items-center justify-end gap-2">
        <span className="mr-auto text-[12px] text-[#777]">
          {body.length} / {MAX}자 · 20자 이상
        </span>
        <button type="button" className="dsu-btn plain" disabled={busy} onClick={onClose}>
          닫기
        </button>
        {!advisory && (
          <button type="button" className="dsu-btn red" disabled={busy || body.trim().length < 20} onClick={() => send(false)}>
            {busy ? '검토 중…' : findings.length > 0 ? '보내기 (위반 1회 기록)' : '보내기'}
          </button>
        )}
      </div>
    </div>
  )
}
