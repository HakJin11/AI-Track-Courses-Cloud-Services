import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'

// 좌측 메뉴 순서: 공지사항 → 조회 → 강의 펀딩 시스템 → 예비수강 → 수강신청 [결정]
// 아이콘은 실제 사이트 아이콘과 비슷한 모양으로 다시 그린 것 [스크린샷]

const stroke = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round' } as const

const icons: Record<string, ReactNode> = {
  notice: (
    <>
      <path {...stroke} d="M7 10.5v5l3.2.6 7.3 4.2V5.7l-7.3 4.2z" className="icon-body" />
      <path {...stroke} d="M10.2 16.2l1.6 4.6" />
      <ellipse cx="6.4" cy="13" rx="2" ry="2.6" className="icon-accent" />
      <path {...stroke} d="M19.6 11.4v3.2" />
    </>
  ),
  lookup: (
    <>
      <path {...stroke} d="M6 8.5h9.5v11.8H6z" className="icon-shadow" />
      <path {...stroke} d="M9 5.2h7l3.4 3.4v10.6H9z" className="icon-body" />
      <path {...stroke} d="M16 5.2v3.4h3.4" />
      <path d="M11.4 11.4h5.6M11.4 13.8h5.6M11.4 16.2h4" className="icon-lines" />
    </>
  ),
  funding: (
    <>
      <path {...stroke} d="M6 8.5h9.5v11.8H6z" className="icon-shadow" />
      <path {...stroke} d="M9 5.2h7l3.4 3.4v10.6H9z" className="icon-body" />
      <path {...stroke} d="M16 5.2v3.4h3.4" />
      <path d="M14.2 16.6l-2.7-2.5a1.6 1.6 0 0 1 2.3-2.2l.4.4.4-.4a1.6 1.6 0 0 1 2.3 2.2z" className="icon-accent" />
    </>
  ),
  pre: (
    <>
      <path {...stroke} d="M6 8.5h9.5v11.8H6z" className="icon-shadow" />
      <path {...stroke} d="M9 5.2h7l3.4 3.4v10.6H9z" className="icon-body" />
      <path {...stroke} d="M16 5.2v3.4h3.4" />
      <circle cx="14.2" cy="14.4" r="2.9" className="icon-ring" />
      <path d="M14.2 12.9v1.6l1.1.8" className="icon-lines" />
    </>
  ),
  register: (
    <>
      <path {...stroke} d="M6 8.5h9.5v11.8H6z" className="icon-shadow" />
      <path {...stroke} d="M9 5.2h7l3.4 3.4v10.6H9z" className="icon-body" />
      <path {...stroke} d="M16 5.2v3.4h3.4" />
      <path d="M11.6 14.2l1.9 1.9 3.4-3.6" className="icon-lines" />
    </>
  ),
}

export const MENU = [
  { key: 'notice', path: '/notice', label: ['공지사항'] },
  { key: 'lookup', path: '/lookup', label: ['조회'] },
  { key: 'funding', path: '/funding', label: ['강의 펀딩', '시스템'] },
  { key: 'pre', path: '/pre', label: ['예비수강'], period: '예비수강' },
  { key: 'register', path: '/register', label: ['수강신청'], period: '수강신청' },
] as const

const iconBox = (active: boolean) =>
  `side-icon flex h-[40px] w-[40px] items-center justify-center rounded-[3px] ${
    active ? 'active bg-brand' : 'bg-[#e8e8e8] group-hover:bg-[#dedede]'
  }`
const labelText = (active: boolean) =>
  `mt-[7px] text-center text-[13px] font-extrabold leading-[1.25] ${active ? 'text-black' : 'text-[#555] group-hover:text-black'}`

function MenuFace({ menu, active }: { menu: (typeof MENU)[number]; active: boolean }) {
  return (
    <>
      <span className={iconBox(active)}>
        <svg viewBox="0 0 26 26" width="30" height="30" aria-hidden>
          {icons[menu.key]}
        </svg>
      </span>
      <span className={labelText(active)}>
        {menu.label.map((line) => (
          <span key={line} className="block">
            {line}
          </span>
        ))}
      </span>
    </>
  )
}

export function Sidebar({
  collapsed,
  onToggle,
  onPeriod,
  onNavigate,
}: {
  collapsed: boolean
  onToggle: () => void
  onPeriod: (menu: string) => void
  onNavigate: () => void
}) {
  return (
    <>
      {!collapsed && <button type="button" className="sidebar-backdrop" aria-label="메뉴 닫기" onClick={onToggle} />}
      <nav
        aria-label="주 메뉴"
        inert={collapsed}
        className={`dsu-sidebar fixed bottom-0 left-0 top-[88px] z-20 w-[93px] overflow-y-auto bg-white pb-6 pr-[13px] pt-[24px] shadow-[2px_0_6px_rgba(0,0,0,0.10)] transition-transform duration-200 ${
          collapsed ? '-translate-x-[110px]' : 'translate-x-0'
        }`}
      >
        <ul className="m-0 list-none p-0">
          {MENU.map((m, i) => (
            <li key={m.key} className="flex flex-col items-center">
              {i > 0 && <span aria-hidden className="my-[19px] block h-px w-[16px] bg-[#bbb]" />}
              {'period' in m ? (
                // 예비수강 · 수강신청: 화면을 옮기지 않고 기간 안내만 띄운다 → 닫으면 보던 화면 그대로 [결정]
                <button
                  type="button"
                  onClick={() => { onNavigate(); onPeriod(m.period) }}
                  className="group flex cursor-pointer flex-col items-center border-0 bg-transparent p-0 font-[inherit]"
                >
                  <MenuFace menu={m} active={false} />
                </button>
              ) : (
                <NavLink to={m.path} onClick={onNavigate} className="group flex flex-col items-center no-underline">
                  {({ isActive }) => <MenuFace menu={m} active={isActive} />}
                </NavLink>
              )}
            </li>
          ))}
        </ul>
      </nav>
      <button
        type="button"
        onClick={onToggle}
        aria-label={collapsed ? '메뉴 펼치기' : '메뉴 접기'}
        aria-expanded={!collapsed}
        className={`sidebar-toggle fixed top-[88px] z-20 flex h-[36px] w-[28px] items-center justify-center rounded-r-full bg-white pr-[3px] text-[20px] leading-none text-brand shadow-[2px_1px_5px_rgba(0,0,0,0.15)] transition-[left] duration-200 ${
          collapsed ? 'left-0' : 'left-[93px]'
        }`}
      >
        <span className="toggle-word">메뉴</span>
        {collapsed ? '›' : '‹'}
      </button>
    </>
  )
}
