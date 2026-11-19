import { useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Header } from './components/Header'
import { Sidebar } from './components/Sidebar'
import { DemoMenu } from './pages/DemoMenu'
import { FundingPage } from './pages/funding/FundingPage'
import { SessionProvider } from './session'

export default function App() {
  // 좁은 화면(모바일)에서는 메뉴를 접은 채로 시작한다
  const [collapsed, setCollapsed] = useState(() => window.innerWidth < 640)
  return (
    <SessionProvider>
      <BrowserRouter>
        <Header />
        <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((v) => !v)} />
        <main
          className={`min-h-screen pb-16 pt-[81px] pl-[clamp(12px,7.2vw,140px)] pr-[clamp(12px,5.6vw,109px)] transition-[margin] duration-200 ${
            collapsed ? 'ml-0' : 'ml-0 sm:ml-[93px]'
          }`}
        >
          <Routes>
            <Route path="/" element={<Navigate to="/funding" replace />} />
            <Route path="/notice" element={<DemoMenu key="notice" menu="notice" />} />
            <Route path="/lookup" element={<DemoMenu key="lookup" menu="lookup" />} />
            <Route path="/funding" element={<FundingPage />} />
            <Route path="/pre" element={<DemoMenu key="pre" menu="pre" />} />
            <Route path="/register" element={<DemoMenu key="register" menu="register" />} />
            <Route path="*" element={<Navigate to="/funding" replace />} />
          </Routes>
        </main>
      </BrowserRouter>
    </SessionProvider>
  )
}
