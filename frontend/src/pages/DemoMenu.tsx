import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Notice, Tabs } from '../components/ui'

// 공지사항: 실제 사이트와 같은 모양만 두고 "시연용 메뉴" 안내 [결정]
// (조회는 pages/lookup, 예비수강 · 수강신청은 누르면 기간 안내만 띄운다 → components/PeriodNotice)
const TABS = ['수강신청 안내', '시스템 유의사항', '학생수강정보']

export function DemoMenu() {
  const [tab, setTab] = useState(0)
  return (
    <div>
      <Tabs tabs={TABS.map((label, i) => ({ key: String(i), label }))} value={String(tab)} onChange={(k) => setTab(Number(k))} />
      <Notice className="mt-[11px]">
        시연용 메뉴입니다.
        <br />이 시연에서는 <b>강의 펀딩 시스템</b>과 <b>조회</b> 메뉴가 동작합니다.
        <br />
        <br />※ 왼쪽 메뉴에서 '강의 펀딩 시스템'을 누르거나{' '}
        <Link to="/funding" className="font-bold underline">
          여기
        </Link>
        를 눌러 이동해 주세요.
      </Notice>
    </div>
  )
}
