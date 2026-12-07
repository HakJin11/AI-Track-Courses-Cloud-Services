import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Notice, Tabs } from '../components/ui'
import { DEMO_QUERY } from '../components/GuideBox'
import { useSession } from '../session'

// 공지사항: 실제 사이트와 같은 모양에 가상 공지(강의 펀딩 시스템 사용 안내)를 올려 둔다 [결정 12.7]
// 나머지 탭은 실제 사이트처럼 "등록된 결과가 없습니다." [스크린샷]
// (조회는 pages/lookup, 예비수강 · 수강신청은 누르면 기간 안내만 띄운다 → components/PeriodNotice)
const TABS = ['수강신청 안내', '시스템 유의사항', '학생수강정보']

export function DemoMenu() {
  const [tab, setTab] = useState(0)
  const { info } = useSession()
  return (
    <div>
      <Tabs tabs={TABS.map((label, i) => ({ key: String(i), label }))} value={String(tab)} onChange={(k) => setTab(Number(k))} />
      {tab !== 0 && <Notice className="mt-[11px]">등록된 결과가 없습니다.</Notice>}
      {tab === 0 && (
        <>
          <Notice className="mt-[11px]">
            [가상 공지] 강의 펀딩 시스템 사용 안내
            <br />※ 시연용으로 만든 가상 공지입니다. 이 시연에서는 <b>강의 펀딩 시스템</b>과 <b>조회</b> 메뉴가 동작합니다.
          </Notice>
          <section aria-label="강의 펀딩 시스템 사용 안내" className="notice-post">
            <p>듣고 싶은 수업을 함께 요청하는 메뉴입니다. 비슷한 강의와 펀딩을 찾고, 참여 의향을 학교에 전달합니다. 금전 결제는 없습니다.</p>
            <ol className="guide-steps">
              <li><b>01. 비슷한 수업 찾기</b><span>{DEMO_QUERY}처럼 키워드로 검색해 개설 강의와 펀딩의 학습 목표를 비교합니다.</span></li>
              <li><b>02. 신청하거나 새로 제안하기</b><span>맞는 펀딩에 신청합니다. 없다면 새 펀딩에서 키워드와 희망 형태를 정해 AI 초안을 만들 수 있습니다.</span></li>
              <li><b>03. 학교 검토로 연결</b><span>LLM 앱 개발 실습은 19명 → 20명에 도달하면 검토 목록에 등록됩니다. 가상관리자로 바꿔 계획서·엑셀을 확인하세요.</span></li>
            </ol>
            <p>로그인 없이 오른쪽 위 가상 계정 선택에서 학생·교수·관리자로 전환할 수 있습니다. 전부 가상 데이터입니다.</p>
            <p>※ 신청·글은 내 브라우저에만 보입니다. 가상 계정 선택 → 데모 초기화로 처음 상태로 돌릴 수 있습니다.</p>
            <p>※ AI는 외부 AI 서비스를 쓰지 않고 직접 돌리는 모델(의미 검색 {info.ai_models?.embed ?? 'bge-m3'}, 초안·표현 점검 {info.ai_models?.llm ?? 'qwen3:4b'})로 처리합니다. 서버를 켠 뒤 사용한 토큰 수는 가상관리자 → 기준 설정 맨 아래에서 볼 수 있습니다.</p>
            <p>
              <Link to="/funding" className="dsu-btn dark" data-testid="notice-go-funding">강의 펀딩 시스템으로 이동</Link>
            </p>
          </section>
        </>
      )}
    </div>
  )
}
