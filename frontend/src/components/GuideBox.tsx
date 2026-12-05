import { useState } from 'react'
import { useSession } from '../session'

const KEY = 'dsu-guide-closed'
export const DEMO_QUERY = 'LLM·챗봇·앱 개발'

function readClosed(): boolean {
  try {
    const saved = localStorage.getItem(KEY)
    // 첫 방문: PC(심사위원·투표자가 처음 여는 화면)는 추천 순서를 펼쳐 보여 주고, 휴대폰은 검색창이 먼저 보이게 접어 둔다.
    return saved === null ? window.innerWidth < 1024 : saved === '1'
  } catch {
    return true
  }
}

/**
 * 첫 화면 사용 안내: 심사위원·투표자가 설명 없이 혼자 써 볼 수 있게 한다 [대회 안내: 사전 검토] [STAGES 3단계 ③]
 * 가상 계정 고르는 법과 추천 순서를 보여 주고, 닫으면 이 브라우저에서는 접어 둔다.
 */
export function GuideBox() {
  const { info } = useSession()
  const [closed, setClosed] = useState(readClosed)
  const toggle = (next: boolean) => {
    setClosed(next)
    try {
      localStorage.setItem(KEY, next ? '1' : '0')
    } catch {
      /* 저장이 막혀 있어도 이번 화면에서는 동작한다 */
    }
  }

  return (
    <section aria-label="사용 안내" className="guide-box">
      <div className="guide-top">
        <div>
          <h2>듣고 싶은 수업을 함께 요청하세요</h2>
          <p>비슷한 강의와 펀딩을 찾고, 참여 의향을 학교에 전달합니다. 금전 결제는 없습니다.</p>
        </div>
        <button type="button" className="dsu-btn plain" aria-expanded={!closed} aria-controls="funding-guide" onClick={() => toggle(!closed)}>
          {closed ? '사용 안내' : '안내 접기'}
        </button>
      </div>
      {!closed && <div id="funding-guide" className="guide-details">
        <ol className="guide-steps">
          <li><b>01. 비슷한 수업 찾기</b><span>{DEMO_QUERY}처럼 키워드로 검색해 개설 강의와 펀딩의 학습 목표를 비교합니다.</span></li>
          <li><b>02. 신청하거나 새로 제안하기</b><span>맞는 펀딩에 신청합니다. 없다면 새 펀딩에서 키워드와 희망 형태를 정해 AI 초안을 만들 수 있습니다.</span></li>
          <li><b>03. 학교 검토로 연결</b><span>LLM 앱 개발 실습은 19명 → 20명에 도달하면 검토 목록에 등록됩니다. 가상관리자로 바꿔 계획서·엑셀을 확인하세요.</span></li>
        </ol>
        <p>로그인 없이 오른쪽 위 가상 계정 선택에서 학생·교수·관리자로 전환할 수 있습니다. 전부 가상 데이터입니다.</p>
        <p>※ 신청·글은 내 브라우저에만 보입니다. 가상 계정 선택 → 데모 초기화로 처음 상태로 돌릴 수 있습니다.</p>
        <p>※ AI는 외부 유료 AI API 없이 무료 모델(의미 검색 {info.ai_models?.embed ?? 'bge-m3'}, 초안·표현 점검 {info.ai_models?.llm ?? 'qwen3:4b'})만 씁니다. 서버를 켠 뒤 사용한 토큰 수는 가상관리자 → 기준 설정 맨 아래에서 볼 수 있습니다.</p>
      </div>}
    </section>
  )
}
