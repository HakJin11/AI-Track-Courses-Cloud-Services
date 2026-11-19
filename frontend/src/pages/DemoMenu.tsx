import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Notice, SectionTitle, Tabs } from '../components/ui'

// 공지사항 · 조회 · 예비수강 · 수강신청: 실제 사이트와 같은 모양만 두고, 누르면 "시연용 메뉴" 안내 [결정]
const PAGES = {
  notice: { tabs: ['수강신청 안내', '시스템 유의사항', '학생수강정보'], title: null },
  lookup: { tabs: ['개설강좌', '센텀캠퍼스(교양)', '미이수필수과목', '수강신청 내역조회'], title: null },
  pre: { tabs: null, title: '예비수강 일정' },
  register: { tabs: null, title: '수강신청 일정' },
} as const

export function DemoMenu({ menu }: { menu: keyof typeof PAGES }) {
  const page = PAGES[menu]
  const [tab, setTab] = useState(0)
  return (
    <div>
      {page.tabs && (
        <Tabs
          tabs={page.tabs.map((label, i) => ({ key: String(i), label }))}
          value={String(tab)}
          onChange={(k) => setTab(Number(k))}
        />
      )}
      {page.title && <SectionTitle>{page.title}</SectionTitle>}
      <Notice className={page.tabs ? 'mt-[11px]' : ''}>
        시연용 메뉴입니다.
        <br />이 시연에서는 <b>강의 펀딩 시스템</b> 메뉴만 동작합니다.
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
