import { useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Header } from './components/Header'
import { PeriodNotice } from './components/PeriodNotice'
import { Sidebar } from './components/Sidebar'
import { DemoMenu } from './pages/DemoMenu'
import { FundingPage } from './pages/funding/FundingPage'
import { LookupPage } from './pages/lookup/LookupPage'
import { SessionProvider } from './session'

/** 주소로 바로 들어온 /pre · /register: 기간 안내를 띄우고 강의 펀딩 화면으로 보낸다 */
function PeriodRoute({ menu, onOpen }: { menu: string; onOpen: (menu: string) => void }) {
  useEffect(() => onOpen(menu), [menu, onOpen])
  return <Navigate to="/funding" replace />
}

export default function App() {
  // 좁은 화면(모바일)에서는 메뉴를 접은 채로 시작한다
  const [collapsed, setCollapsed] = useState(() => window.innerWidth < 640)
  // 예비수강 · 수강신청은 화면을 옮기지 않고 기간 안내만 띄운다 → 닫으면 보던 화면 그대로 [결정]
  const [period, setPeriod] = useState<string | null>(null)
  return (
    <SessionProvider>
      <BrowserRouter>
        <Header />
        <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((v) => !v)} onPeriod={setPeriod} />
        {period && <PeriodNotice menu={period} onClose={() => setPeriod(null)} />}
        <main
          className={`min-h-screen pb-16 pt-[81px] pl-[clamp(12px,7.2vw,140px)] pr-[clamp(12px,5.6vw,109px)] transition-[margin] duration-200 ${
            collapsed ? 'ml-0' : 'ml-0 sm:ml-[93px]'
          }`}
        >
          <Routes>
            <Route path="/" element={<Navigate to="/funding" replace />} />
            <Route path="/notice" element={<DemoMenu />} />
            <Route path="/lookup" element={<LookupPage />} />
            <Route path="/funding" element={<FundingPage />} />
            <Route path="/pre" element={<PeriodRoute menu="예비수강" onOpen={setPeriod} />} />
            <Route path="/register" element={<PeriodRoute menu="수강신청" onOpen={setPeriod} />} />
            <Route path="*" element={<Navigate to="/funding" replace />} />
          </Routes>
        </main>
      </BrowserRouter>
    </SessionProvider>
  )
}
