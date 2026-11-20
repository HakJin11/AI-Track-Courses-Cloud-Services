import { useState } from 'react'

const KEY = 'dsu-guide-closed'
export const DEMO_QUERY = 'LLM·챗봇·앱 개발'

function readClosed(): boolean {
  try {
    const saved = localStorage.getItem(KEY)
    // 처음 온 휴대폰 화면에서는 접어 둔다 (안내 상자가 첫 화면을 다 가리지 않게). '사용 안내 보기'로 펼친다
    return saved === null ? window.innerWidth < 640 : saved === '1'
  } catch {
    return false
  }
}

/**
 * 첫 화면 사용 안내: 심사위원·투표자가 설명 없이 혼자 써 볼 수 있게 한다 [대회 안내: 사전 검토] [STAGES 3단계 ③]
 * 가상 계정 고르는 법과 추천 순서를 보여 주고, 닫으면 이 브라우저에서는 접어 둔다.
 */
export function GuideBox({ onTry }: { onTry: (query: string) => void }) {
  const [closed, setClosed] = useState(readClosed)
  const toggle = (next: boolean) => {
    setClosed(next)
    try {
      localStorage.setItem(KEY, next ? '1' : '0')
    } catch {
      /* 저장이 막혀 있어도 이번 화면에서는 동작한다 */
    }
  }

  if (closed) {
    return (
      <p className="m-0 mt-[8px] text-right">
        <button type="button" className="dsu-btn plain !h-[22px] !px-2 !text-[12px]" onClick={() => toggle(false)}>
          사용 안내 보기
        </button>
      </p>
    )
  }
  return (
    <section aria-label="사용 안내" className="mt-[11px] border border-line bg-panel px-[14px] py-[11px]">
      <div className="flex items-start gap-2">
        <h2 className="m-0 flex-1 text-[14px] font-extrabold">
          처음 오셨나요? 강의 펀딩은 <span className="text-brand">열리지 않은 수업을 학생들이 함께 요청</span>하는 메뉴입니다.
        </h2>
        <button type="button" className="dsu-btn plain !h-[22px] !px-2 !text-[12px]" onClick={() => toggle(true)}>
          닫기
        </button>
      </div>
      <ol className="m-0 mt-[7px] list-decimal space-y-[3px] pl-[20px] text-[13px] leading-[1.55]">
        <li>
          로그인은 없습니다. 오른쪽 위 <b>가상 계정 선택</b>에서 학생·교수·관리자 계정을 바꿔 가며 써 볼 수 있습니다. (전부 가상 데이터)
        </li>
        <li>
          키워드에 <b>{DEMO_QUERY}</b>을 넣고 검색하면 이미 열린 강의와 비슷한 펀딩이 함께 나옵니다.{' '}
          <button type="button" className="dsu-btn dark !h-[22px] !px-2 !text-[12px]" onClick={() => onTry(DEMO_QUERY)}>
            이 검색어로 해 보기
          </button>
        </li>
        <li>
          <b>LLM 앱 개발 실습</b>을 신청하면 19명 → 20명으로 목표에 도달하고, 학교 검토 목록에 자동으로 올라갑니다.
        </li>
        <li>
          가상 계정을 <b>가상관리자</b>로 바꾸면 검토 목록 · 계획서 갱신 · 엑셀 다운로드를 볼 수 있습니다.
        </li>
        <li>
          원하는 수업이 없으면 <b>새 펀딩</b> 탭에서 키워드와 희망 형태를 정해 AI 초안으로 직접 열 수 있습니다.
        </li>
      </ol>
      <p className="m-0 mt-[7px] text-[12px] text-[#777]">
        ※ 여기서 한 신청·글은 내 브라우저에만 보입니다. 처음 상태로 돌리려면 가상 계정 선택 → 데모 초기화를 누르세요.
      </p>
    </section>
  )
}
