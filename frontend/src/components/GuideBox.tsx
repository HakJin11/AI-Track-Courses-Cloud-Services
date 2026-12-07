import { Link } from 'react-router-dom'

export const DEMO_QUERY = 'LLM·챗봇·앱 개발'

/**
 * 첫 화면 사용 안내: 심사위원·투표자가 설명 없이 혼자 써 볼 수 있게 한다 [대회 안내: 사전 검토] [STAGES 3단계 ③]
 * 검색창이 먼저 보이게 여기엔 한 줄만 두고, 추천 순서·가상 계정·AI 모델 안내는 공지사항의 가상 공지에 둔다 [결정 12.7]
 */
export function GuideBox() {
  return (
    <section aria-label="사용 안내" className="guide-box">
      <div className="guide-top">
        <div>
          <h2>듣고 싶은 수업을 함께 요청하세요</h2>
          <p>비슷한 강의와 펀딩을 찾고, 참여 의향을 학교에 전달합니다. 금전 결제는 없습니다.</p>
        </div>
        <Link to="/notice" className="dsu-btn plain" data-testid="guide-link">사용 안내</Link>
      </div>
    </section>
  )
}
